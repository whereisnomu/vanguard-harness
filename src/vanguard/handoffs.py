"""Safe, bounded semantic handoffs between Vanguard execution contexts."""

import hashlib
import json
import re
from pathlib import Path

from .evaluation import is_link
from .storage import write_bytes

MAX_BYTES = 16 * 1024
_REVISION_FIELDS = {"head", "index_sha256", "files_sha256"}
_DIGEST = re.compile(r"[a-f0-9]{40,64}\Z")
_SHA256 = re.compile(r"[a-f0-9]{64}\Z")
_TASK_ID = re.compile(r"[a-z][a-z0-9-]{0,39}\Z")
_RUN_ID = re.compile(r"(?:[a-z][a-z0-9-]{0,39}|[a-f0-9]{12})\Z")
_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,159}\Z")
_KINDS = {"native_session", "fresh_invocation", "local_checkpoint"}
_STATUSES = {"pass", "fail", "unknown", "blocked", "pending"}
_INPUT_FIELDS = {
    "task_id", "attempt", "criteria", "verified_revision", "changed_artifacts",
    "blockers", "next_action", "capabilities", "continuation_kind",
}


def _safe_id(value, label):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError(f"Invalid {label}")
    return value


def _revision(value):
    if value is None:
        return None
    if (not isinstance(value, dict) or set(value) != _REVISION_FIELDS
            or any(not isinstance(value[k], str) or not _DIGEST.fullmatch(value[k])
                   for k in _REVISION_FIELDS)):
        raise ValueError("Invalid verified revision")
    return dict(value)


def create(*, spec, task_id, attempt, criteria, verified_revision,
           changed_artifacts, blockers, next_action, capabilities, continuation_kind,
           goal_sha256=None):
    """Build a transcript-free handoff bound to the exact spec and verified revision."""
    if not isinstance(spec, str) or not spec:
        raise ValueError("Specification is required")
    if goal_sha256 is not None and (not isinstance(goal_sha256, str) or not _SHA256.fullmatch(goal_sha256)):
        raise ValueError("Invalid goal digest")
    _safe_id(task_id, "task id")
    if type(attempt) is not int or attempt < 1:
        raise ValueError("Attempt must be positive")
    if not isinstance(continuation_kind, str) or continuation_kind not in _KINDS:
        raise ValueError("Invalid continuation kind")
    if not isinstance(criteria, list) or len(criteria) > 256:
        raise ValueError("Invalid criteria")
    safe_criteria = []
    for item in criteria:
        if (not isinstance(item, dict) or set(item) != {"id", "status"}
                or not isinstance(item["status"], str) or item["status"] not in _STATUSES):
            raise ValueError("Invalid criterion status")
        safe_criteria.append({"id": _safe_id(item["id"], "criterion id"), "status": item["status"]})
    collections = (changed_artifacts, blockers, capabilities)
    if any(not isinstance(items, list) or len(items) > 256 for items in collections):
        raise ValueError("Invalid handoff list")
    for items, label in zip(collections, ("artifact id", "blocker code", "capability")):
        for item in items:
            _safe_id(item, label)
    result = {
        "version": 1,
        "spec_sha256": hashlib.sha256(spec.encode("utf-8")).hexdigest(),
        "task_id": task_id,
        "attempt": attempt,
        "criteria": safe_criteria,
        "verified_revision": _revision(verified_revision),
        "changed_artifacts": list(dict.fromkeys(changed_artifacts)),
        "blockers": list(dict.fromkeys(blockers)),
        "next_action": _safe_id(next_action, "next action"),
        "capabilities": list(dict.fromkeys(capabilities)),
        "continuation_kind": continuation_kind,
    }
    if goal_sha256 is not None:
        result["goal_sha256"] = goal_sha256
    if len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > MAX_BYTES:
        raise ValueError("Handoff exceeds 16 KiB")
    return result


def validate(handoff, *, current_spec, current_revision, current_goal_sha256=None):
    """Check provenance; stale context becomes a blocker and cannot replace current truth."""
    if (not isinstance(handoff, dict) or type(handoff.get("version")) is not int
            or handoff["version"] != 1):
        raise ValueError("Unsupported handoff")
    required = _INPUT_FIELDS | {"version", "spec_sha256"}
    if set(handoff) not in (required, required | {"goal_sha256"}):
        raise ValueError("Invalid handoff fields")
    saved_spec_hash = handoff["spec_sha256"]
    if not isinstance(saved_spec_hash, str) or not _SHA256.fullmatch(saved_spec_hash):
        raise ValueError("Invalid handoff specification digest")
    encoded = json.dumps(handoff, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) > MAX_BYTES:
        raise ValueError("Handoff exceeds 16 KiB")
    current_revision = _revision(current_revision)
    saved_goal_hash = handoff.get("goal_sha256")
    result = create(spec=current_spec, goal_sha256=saved_goal_hash,
                    **{key: handoff[key] for key in _INPUT_FIELDS})
    spec_stale = saved_spec_hash != result["spec_sha256"]
    revision_stale = result["verified_revision"] != current_revision
    goal_stale = saved_goal_hash != current_goal_sha256
    result["spec_sha256"] = saved_spec_hash
    result["stale"] = spec_stale or revision_stale or goal_stale
    added = [name for stale, name in ((spec_stale, "stale-spec"), (revision_stale, "stale-revision"),
                                      (goal_stale, "stale-goal")) if stale]
    result["blockers"] = list(dict.fromkeys([*result["blockers"], *added]))
    return result


class HandoffStore:
    """Persist a controller handoff for a single run, task and attempt."""

    def __init__(self, run_root, run_id):
        if not isinstance(run_id, str) or not _RUN_ID.fullmatch(run_id):
            raise ValueError("Invalid handoff run identity")
        self.root = Path(run_root)
        self.run_id = run_id

    def _path(self, task_id, attempt):
        if not isinstance(task_id, str) or not _TASK_ID.fullmatch(task_id):
            raise ValueError("Invalid handoff task id")
        if type(attempt) is not int or attempt < 1:
            raise ValueError("Invalid handoff attempt")
        path = self.root
        for component in ("", "handoffs", task_id, f"{attempt}.json"):
            path = path / component
            try:
                details = path.lstat()
            except FileNotFoundError:
                continue
            if is_link(details):
                raise ValueError("Linked handoff path")
        return path

    @staticmethod
    def _check_identity(task_id, attempt, record):
        if (not isinstance(record, dict) or record.get("task_id") != task_id
                or record.get("attempt") != attempt):
            raise ValueError("Handoff identity does not match task and attempt")

    def save(self, task_id, attempt, record, **context):
        path = self._path(task_id, attempt)
        self._check_identity(task_id, attempt, record)
        if validate(record, **context)["stale"]:
            raise ValueError("Cannot save stale handoff")
        envelope = {"run_id": self.run_id, "handoff": record}
        data = json.dumps(envelope, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        if len(data) > MAX_BYTES:
            raise ValueError("Handoff exceeds 16 KiB")
        write_bytes(path, data)
        return path

    def read(self, task_id, attempt, **context):
        path = self._path(task_id, attempt)
        try:
            with path.open("rb") as stream:
                data = stream.read(MAX_BYTES + 1)
        except FileNotFoundError:
            return None
        if len(data) > MAX_BYTES:
            raise ValueError("Handoff exceeds 16 KiB")
        envelope = json.loads(data)
        if (not isinstance(envelope, dict) or set(envelope) != {"run_id", "handoff"}
                or envelope["run_id"] != self.run_id):
            raise ValueError("Handoff run identity does not match")
        record = envelope["handoff"]
        self._check_identity(task_id, attempt, record)
        return validate(record, **context)
