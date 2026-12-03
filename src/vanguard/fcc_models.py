"""Read the Anthropic Messages model catalog from a configured FCC origin."""

import json
import os
import re
from contextlib import contextmanager, suppress
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from socket import SHUT_RDWR
from threading import Event, Timer
from urllib.parse import urlsplit

from .profiles import claude_transport

_TIMEOUT = 5
_MAX_BYTES = 256 * 1024
_MAX_RECORDS = 1000
_MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+~-]{0,255}")


@contextmanager
def _read_deadline(sock):
    # A socket timeout alone allows a peer to keep the request open by trickling bytes.
    expired = Event()

    def interrupt():
        expired.set()
        with suppress(OSError):
            sock.shutdown(SHUT_RDWR)

    timer = Timer(_TIMEOUT, interrupt)
    timer.daemon = True
    timer.start()
    try:
        yield
    finally:
        timer.cancel()
        if expired.is_set():
            raise TimeoutError from None


def _fetch_catalog(url, headers):
    connection_type = HTTPSConnection if url.scheme == "https" else HTTPConnection
    connection = connection_type(url.hostname, url.port, timeout=_TIMEOUT)
    try:
        connection.connect()
        with _read_deadline(connection.sock):
            connection.request("GET", "/v1/models?view=messages", headers=headers)
            with connection.getresponse() as response:
                status = response.status
                if status != 200:
                    return status, b""
                length = response.length
                body = response.read(_MAX_BYTES + 1)
                if length is not None and len(body) < min(length, _MAX_BYTES + 1):
                    raise HTTPException
                return status, body
    except TimeoutError:
        raise ValueError("FCC model discovery timed out.") from None
    except (HTTPException, OSError, ValueError):
        raise ValueError("FCC model discovery transport error.") from None
    finally:
        connection.close()


def _reject_json_constant(_):
    raise ValueError


def _catalog_entries(body):
    try:
        payload = json.loads(body, parse_constant=_reject_json_constant)
    except (ValueError, RecursionError):
        raise ValueError("FCC model discovery received an invalid payload.") from None
    entries = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        raise ValueError("FCC model discovery received an invalid payload.")
    if len(entries) > _MAX_RECORDS:
        raise ValueError("FCC model discovery exceeded the record limit.")
    return entries


def list_fcc_models(selected):
    route = claude_transport(selected)
    if route.kind != "fcc":
        raise ValueError("Claude model listing requires an FCC profile.")

    token = os.environ.get(route.key_env)
    # RFC 6750 b64token allows underscores and trailing equals signs.
    if token and not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token):
        raise ValueError("FCC model discovery requires a valid Bearer token.")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    status, body = _fetch_catalog(urlsplit(route.base_url), headers)
    if status != 200:
        raise ValueError("FCC model discovery received an HTTP error.")
    if len(body) > _MAX_BYTES:
        raise ValueError("FCC model discovery exceeded the byte limit.")

    models = []
    for item in _catalog_entries(body):
        if not isinstance(item, dict):
            raise ValueError("FCC model discovery received an invalid payload.")
        identifier, name = item.get("id"), item.get("display_name")
        if not isinstance(identifier, str) or not isinstance(name, str):
            raise ValueError("FCC model discovery received an invalid payload.")
        if (_MODEL_ID.fullmatch(identifier) and 0 < len(name) <= 256 and name.isprintable()
                and name.strip() and not (token and (token in identifier or token in name))):
            models.append({"id": identifier, "display_name": name})
    return models
