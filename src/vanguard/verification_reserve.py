"""Persist conservative estimates for mandatory checks without extending a run."""

import hashlib
import json
import math
from pathlib import Path
from threading import Lock

from .storage import read_json, save_json


def check_identity(argv, environment, toolchain):
    if not argv or environment is None or toolchain is None:
        return None
    data = json.dumps([argv, environment, toolchain], sort_keys=True).encode()
    return hashlib.sha256(data).hexdigest()


class VerificationReserve:
    def __init__(self, directory, fallback_seconds):
        if not math.isfinite(fallback_seconds) or fallback_seconds <= 0:
            raise ValueError("A positive verification limit is required")
        self.path = Path(directory) / "verification-reserve.json"
        self.fallback = float(fallback_seconds)
        self.lock = Lock()
        self.data = read_json(self.path, {"version": 1, "checks": {}})
        if self.data.get("version") != 1 or not isinstance(self.data.get("checks"), dict):
            raise ValueError("Invalid verification reserve")

    def observe(self, key, seconds, *, passed):
        if key is None:
            return
        if not isinstance(seconds, (float, int)) or not math.isfinite(seconds) or seconds < 0:
            raise ValueError("Invalid check duration")
        with self.lock:
            row = self.data["checks"].setdefault(key, {"maximum": 0, "successes": 0})
            row["maximum"] = max(row["maximum"], seconds)
            row["successes"] += int(bool(passed))
            save_json(self.path, self.data)

    def required(self, keys):
        with self.lock:
            total = 0.0
            for key in keys:
                row = self.data["checks"].get(key, {})
                total += 1.25 * row["maximum"] if row.get("successes", 0) else self.fallback
            return total


def observed_progress(before, after):
    """Only a formerly failing, identically positioned check becoming green is progress."""
    if len(before) != len(after):
        return False
    def passed(check):
        return check.get("code") == 0 and not check.get("timeout")
    old = {i for i, check in enumerate(before) if not passed(check)}
    new = {i for i, check in enumerate(after) if not passed(check)}
    return new < old


def failure_signature(check):
    if check.get("code") == 0 and not check.get("timeout"):
        return None
    data = [check.get("code"), bool(check.get("timeout")), str(check.get("output") or "")]
    return hashlib.sha256(json.dumps(data).encode()).hexdigest()
