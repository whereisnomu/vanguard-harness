"""Bounded, redacted check diagnostics stored outside model context."""

import re
import uuid
from pathlib import Path

from .redact import redact
from .storage import write_bytes

MAX_LOG_BYTES = 256 * 1024
_REF = re.compile(r"check-logs/[0-9a-f]{32}\.log")


def store_log(run_dir, stream, secrets=()):
    stream.seek(0)
    raw = stream.read(MAX_LOG_BYTES + 1)
    truncated = len(raw) > MAX_LOG_BYTES
    if truncated:
        # Never persist a partial final line that could contain a credential.
        raw = raw[:MAX_LOG_BYTES].rsplit(b"\n", 1)[0] if b"\n" in raw[:MAX_LOG_BYTES] else b""
    text = redact(raw.decode("utf-8", errors="replace"), secrets)
    if truncated:
        text += "\n[check log truncated by harness]\n"
    ref = f"check-logs/{uuid.uuid4().hex}.log"
    write_bytes(Path(run_dir) / ref, text.encode("utf-8"))
    return ref


def read_log(run_dir, ref, start_line=1, line_count=120):
    if not isinstance(ref, str) or not _REF.fullmatch(ref):
        raise ValueError("Invalid check log reference")
    if type(start_line) is not int or start_line < 1 or type(line_count) is not int or not 1 <= line_count <= 120:
        raise ValueError("Invalid check log window")
    root = Path(run_dir).resolve()
    path = (root / ref).resolve()
    if not path.is_relative_to(root / "check-logs"):
        raise ValueError("Check log is outside the run")
    with path.open(encoding="utf-8") as stream:
        lines = stream.read(MAX_LOG_BYTES * 4 + 128).splitlines(keepends=True)
    end = start_line - 1 + line_count
    text = "".join(lines[start_line - 1:end])
    return {"text": text[:12000], "start_line": start_line,
            "truncated": end < len(lines) or "[check log truncated by harness]" in text or len(text) > 12000}
