"""Versioned outcome records with controller-checked local evidence."""

import hashlib
import json
import re
import stat
from pathlib import Path, PurePosixPath

from .redact import redact
from .storage import save_json

_MAX_ARTIFACT_BYTES = 10 * 1024 * 1024
_REVISION_FIELDS = {"head", "index_sha256", "files_sha256"}
_ID = re.compile(r"[a-z][a-z0-9-]{0,39}\Z")
_RUN_ID = re.compile(r"(?:[a-z][a-z0-9-]{0,39}|[a-f0-9]{12})\Z")


def _validate_revision(value):
    if (not isinstance(value, dict) or set(value) != _REVISION_FIELDS
            or any(not isinstance(value[k], str) or not re.fullmatch(r"[a-f0-9]{40,64}", value[k])
                   for k in _REVISION_FIELDS)):
        raise ValueError("Invalid candidate revision")
    return dict(value)


class OutcomeStore:
    """Store outcomes per run/task/attempt, validating evidence before writes."""

    @staticmethod
    def browser_verdict(observation, binding):
        """Only an independent, current measurement can confirm a browser criterion."""
        if (not isinstance(observation, dict)
                or any(observation.get(k) != v for k, v in binding.items())
                or type(observation.get("attempt")) is not int):
            return "blocked", "Missing or stale controller browser observation"
        observed = observation.get("observed")
        if not isinstance(observed, str) or not observed.strip():
            return "blocked", "Missing browser result"
        verdict = observation.get("verdict")
        if verdict not in ("pass", "fail"):
            return "blocked", "Browser verification unavailable"
        if observed != binding["expected"]:
            verdict = "fail"
        return verdict, redact(" ".join(observed.split()))[:1000]

    def __init__(self, run_root, run_id, *, max_artifact_bytes=_MAX_ARTIFACT_BYTES):
        if not isinstance(run_id, str) or not _RUN_ID.fullmatch(run_id):
            raise ValueError("Invalid run identity")
        if type(max_artifact_bytes) is not int or not 1 <= max_artifact_bytes <= _MAX_ARTIFACT_BYTES:
            raise ValueError("Invalid artifact size limit")
        self.root = Path(run_root)
        self.run_id = run_id
        self.max_artifact_bytes = max_artifact_bytes

    def _identity(self, task_id, attempt):
        if not isinstance(task_id, str) or not _ID.fullmatch(task_id) or type(attempt) is not int or attempt < 1:
            raise ValueError("Invalid outcome attempt identity")
        return task_id, attempt

    def _path(self, task_id, attempt):
        return self.root / "evaluation" / task_id / str(attempt) / "outcomes.json"

    def _document(self, task_id, attempt):
        path = self._path(task_id, attempt)
        for parent in (self.root, self.root / "evaluation", path.parent, path):
            try:
                info = parent.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
                raise ValueError("Linked outcomes path")
        identity = {"version": 1, "run_id": self.run_id, "task_id": task_id, "attempt": attempt}
        if not path.exists():
            return path, {**identity, "outcomes": []}
        value = json.loads(path.read_text(encoding="utf-8"))
        if (not isinstance(value, dict) or any(value.get(key) != expected for key, expected in identity.items())
                or not isinstance(value.get("outcomes"), list)):
            raise ValueError("Invalid outcomes document")
        return path, value

    def read(self, task_id, attempt):
        task_id, attempt = self._identity(task_id, attempt)
        return self._document(task_id, attempt)[1]

    def _artifact(self, pointer, observer, revision):
        if not isinstance(pointer, dict) or set(pointer) != {"path", "media_type", "sha256", "size", "collector"}:
            raise ValueError("Invalid artifact pointer")
        rel = pointer["path"]
        if not isinstance(rel, str) or "\\" in rel or ":" in rel or "\x00" in rel:
            raise ValueError("Unsafe artifact path")
        parts = PurePosixPath(rel)
        if parts.is_absolute() or len(parts.parts) < 2 or parts.parts[0] != "artifacts" or ".." in parts.parts or "." in parts.parts:
            raise ValueError("Artifact must be inside run artifacts/")
        if (not isinstance(pointer["media_type"], str) or not pointer["media_type"]
                or not isinstance(pointer["collector"], str) or not pointer["collector"]
                or type(pointer["size"]) is not int or not 0 <= pointer["size"] <= self.max_artifact_bytes
                or not isinstance(pointer["sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", pointer["sha256"])):
            raise ValueError("Invalid artifact metadata")
        path = self.root
        for part in parts.parts:
            path = path / part
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
                raise ValueError("Linked artifact path")
        if not stat.S_ISREG(info.st_mode) or info.st_size != pointer["size"]:
            raise ValueError("Missing or mismatched artifact")
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != pointer["sha256"]:
            raise ValueError("Artifact digest mismatch")
        return {**pointer, "revision": revision, "collector": pointer["collector"]}

    def record(self, *, task_id, attempt, criterion_id, revision, verdict, observer,
               expected, observed, artifacts):
        task_id, attempt = self._identity(task_id, attempt)
        revision = _validate_revision(revision)
        if not isinstance(criterion_id, str) or not _ID.fullmatch(criterion_id):
            raise ValueError("Invalid criterion identity")
        if verdict not in {"pass", "fail", "unknown", "blocked"}:
            raise ValueError("Invalid outcome verdict")
        if observer not in {"controller", "worker"}:
            raise ValueError("Invalid outcome observer")
        for value in (expected, observed):
            if not isinstance(value, str) or len(value) > 1000 or any(ord(char) < 32 for char in value):
                raise ValueError("Expected and observed summaries must be safe bounded text")
        if not isinstance(artifacts, list) or len(artifacts) > 32:
            raise ValueError("Invalid artifact list")
        checked = [self._artifact(item, observer, revision) for item in artifacts]
        if observer == "worker":
            verdict = "unknown"
        if verdict == "pass" and (observer != "controller" or not checked):
            raise ValueError("Controller pass requires verified evidence")
        path, document = self._document(task_id, attempt)
        entry = {"criterion_id": criterion_id, "revision": revision, "expected": redact(expected),
                 "observed": redact(observed), "verdict": verdict, "observer": observer,
                 "artifacts": checked}
        document["outcomes"].append(entry)
        save_json(path, document)
        return entry
