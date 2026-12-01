"""Safe, bounded semantic handoffs between Vanguard execution contexts."""

import hashlib
import json
import re

MAX_BYTES = 16 * 1024
_REVISION_FIELDS = {"head", "index_sha256", "files_sha256"}
_DIGEST = re.compile(r"[a-f0-9]{40,64}\Z")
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
           changed_artifacts, blockers, next_action, capabilities, continuation_kind):
    """Build a transcript-free handoff bound to the exact spec and verified revision."""
    if not isinstance(spec, str) or not spec:
        raise ValueError("Specification is required")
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
    if len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > MAX_BYTES:
        raise ValueError("Handoff exceeds 16 KiB")
    return result


def validate(handoff, *, current_spec, current_revision):
    """Check provenance; stale context becomes a blocker and cannot replace current truth."""
    if (not isinstance(handoff, dict) or type(handoff.get("version")) is not int
            or handoff["version"] != 1):
        raise ValueError("Unsupported handoff")
    if set(handoff) != _INPUT_FIELDS | {"version", "spec_sha256"}:
        raise ValueError("Invalid handoff fields")
    saved_spec_hash = handoff["spec_sha256"]
    if not isinstance(saved_spec_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", saved_spec_hash):
        raise ValueError("Invalid handoff specification digest")
    encoded = json.dumps(handoff, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) > MAX_BYTES:
        raise ValueError("Handoff exceeds 16 KiB")
    current_revision = _revision(current_revision)
    result = create(spec=current_spec, **{key: handoff[key] for key in _INPUT_FIELDS})
    spec_stale = saved_spec_hash != result["spec_sha256"]
    revision_stale = result["verified_revision"] != current_revision
    result["spec_sha256"] = saved_spec_hash
    result["stale"] = spec_stale or revision_stale
    added = (["stale-spec"] if spec_stale else []) + (["stale-revision"] if revision_stale else [])
    result["blockers"] = list(dict.fromkeys([*result["blockers"], *added]))
    return result
