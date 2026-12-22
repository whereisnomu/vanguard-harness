"""Model HTTP transport that can stop an owned request at an absolute deadline."""

import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_CONTEXT_ERRORS = ("context length", "context window", "context_length_exceeded", "prompt too long", "n_ctx")


class RequestCancelled(RuntimeError):
    """A controller cancellation ended the owned network operation."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _read(url, value, key_env, timeout, local_only):
    headers = {"Content-Type": "application/json"}
    if token := (os.environ.get(key_env) if key_env else None):
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(
        url, data=json.dumps(value).encode("utf-8") if value is not None else None, headers=headers,
    )
    try:
        if local_only:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect()).open
        elif "Authorization" in headers:
            opener = urllib.request.build_opener(_NoRedirect()).open
        else:
            opener = urllib.request.urlopen
        with opener(request, timeout=timeout) as response:
            data = response.read(MAX_RESPONSE_BYTES + 1)
            if len(data) > MAX_RESPONSE_BYTES:
                return {"kind": "oversized"}, b""
            return {"kind": "ok"}, data
    except urllib.error.HTTPError as error:
        with error:
            body = error.read(4096).decode("utf-8", errors="replace").lower()
        kind = ("context" if error.code in (400, 413, 500)
                and any(term in body for term in _CONTEXT_ERRORS) else "http")
        return {"kind": kind, "status": error.code}, b""
    except (OSError, ValueError):
        return {"kind": "transport"}, b""


def bounded_request(url, value, key_env, timeout, *, deadline=None, cancel_event=None, cancellation_grace=5, local_only=False):
    """Run network I/O in an owned process so even incomplete headers can be cancelled."""
    from .process import run

    timeout_at = time.monotonic() + timeout
    expires_at = timeout_at if deadline is None else min(deadline, timeout_at)
    if cancel_event is not None and cancel_event.is_set():
        raise RequestCancelled("Model request cancelled")
    if expires_at <= time.monotonic():
        raise TimeoutError("Model request deadline expired")
    with tempfile.TemporaryDirectory(prefix="vanguard-model-http-") as directory:
        destination = Path(directory) / "response.bin"
        request = json.dumps({"url": url, "value": value, "key_env": key_env, "timeout": timeout, "local_only": local_only},
                             ensure_ascii=False, allow_nan=False)
        result = run(["{python}", str(Path(__file__).resolve()), str(destination)], directory,
                     timeout=timeout, deadline=expires_at, cancel_event=cancel_event,
                     cancellation_grace=cancellation_grace, input_text=request)
        if result["stop_reason"] == "cancelled":
            raise RequestCancelled("Model request cancelled")
        if result["timeout"]:
            raise TimeoutError("Model request deadline expired")
        if result["code"] != 0:
            raise RuntimeError("Model HTTP transport failed")
        try:
            status = json.loads(result["output"])
            if status["kind"] == "ok":
                with destination.open("rb") as stream:
                    return status, stream.read(MAX_RESPONSE_BYTES + 1)
            return status, b""
        except (OSError, ValueError, TypeError, KeyError) as error:
            raise RuntimeError("Model HTTP transport returned an invalid result") from error


def _child(destination):
    request = json.load(sys.stdin)
    status, data = _read(request["url"], request["value"], request["key_env"], request["timeout"], request.get("local_only", False))
    if status["kind"] == "ok":
        Path(destination).write_bytes(data)
    print(json.dumps(status))


if __name__ == "__main__":
    _child(sys.argv[1])
