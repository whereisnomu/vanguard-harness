"""Opt-in reuse for explicitly repeatable checks on one immutable candidate."""

from dataclasses import dataclass
import hashlib
import importlib.metadata
import json
import platform
from pathlib import Path
import sys


def check_key(*, phase, revision, cwd, argv, environment, oracle, toolchain):
    """Return an opaque identity; unknown context must be represented by None."""
    if (phase != "integration" or revision is None or environment is None
            or oracle is None or toolchain is None or not cwd or not argv):
        return None
    payload = [phase, revision, str(cwd), list(argv), environment, oracle, toolchain]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def verified_toolchain(argv):
    """Describe the current Python runtime only when it executes the check itself."""
    if not isinstance(argv, list) or not argv or not all(isinstance(part, str) for part in argv):
        return None
    try:
        executable = Path(argv[0]).expanduser()
        runtime = Path(sys.executable)
        # A virtual environment may link to its base interpreter on POSIX.
        # Require the invoked environment's path and fingerprint the resolved binary.
        if (executable.absolute() != runtime.absolute()
                or executable.resolve(strict=True) != runtime.resolve(strict=True)
                or not executable.is_file()):
            return None
        with executable.open("rb") as stream:
            executable_hash = hashlib.file_digest(stream, "sha256").hexdigest()
        distributions = sorted(
            (distribution.metadata.get("Name", "").casefold(), distribution.version)
            for distribution in importlib.metadata.distributions()
        )
        identity = {
            "version": 1,
            "python_version": sys.version,
            "executable": {"path": str(executable.absolute()), "resolved": str(executable.resolve()),
                           "sha256": executable_hash},
            "platform": platform.platform(),
            "distributions": distributions,
        }
        payload = json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
        return {**identity, "fingerprint": "sha256:" + hashlib.sha256(payload).hexdigest()}
    except (OSError, RuntimeError, ValueError):
        return None


@dataclass(frozen=True)
class ReusedCheck:
    result: dict
    original_event_id: int
    original_check_ref: dict | None


class CheckExecutionCache:
    """Per-run cache. Callers must opt in and verify the revision around execution."""

    def __init__(self):
        self._verified = {}

    def get(self, key):
        return self._verified.get(key) if key is not None else None

    def record(self, key, result, event_id, source_key=None):
        if (key is not None and result.get("code") == 0 and not result.get("timeout")
                and type(event_id) is int):
            reference = None
            if (isinstance(source_key, tuple) and len(source_key) == 2
                    and source_key[0] is not None and type(source_key[1]) is int):
                reference = {"task": source_key[0], "attempt": source_key[1], "event_id": event_id}
            self._verified[key] = ReusedCheck(dict(result), event_id, reference)
