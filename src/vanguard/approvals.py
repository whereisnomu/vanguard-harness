"""Short-lived approval tokens issued by the CLI, outside the model channel.

``approved=true`` arrives as a tool argument from the model or client. The
derived gate decides *when* a human is required; this module makes the
confirmation itself come from a local CLI invocation. The token is bound to the
reviewed plan hash, expires quickly and is consumed on first use.
"""

import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .storage import read_json, save_json

APPROVAL_FILE = "approval.json"
TASK_ID_RE = re.compile(r"^[a-f0-9]{12}$")
DEFAULT_TTL = 600
MAX_TTL = 3600


def _now():
    return datetime.now(timezone.utc)


def _job_dir(root, task_id):
    if not isinstance(task_id, str) or not TASK_ID_RE.fullmatch(task_id):
        raise ValueError("Invalid task ID; pass the 12-character Vanguard task ID.")
    root = Path(root).expanduser().resolve()
    job = (root / ".vanguard" / "jobs" / task_id).resolve()
    jobs_root = (root / ".vanguard" / "jobs").resolve()
    if not job.is_relative_to(jobs_root) or not (job / "lifecycle.json").is_file():
        raise FileNotFoundError(f"Vanguard task not found: {task_id}")
    return job


def issue(root, task_id, plan_sha256, ttl_seconds=DEFAULT_TTL):
    """Write one approval token for a prepared task and return its record."""
    if type(ttl_seconds) is not int or not 30 <= ttl_seconds <= MAX_TTL:
        raise ValueError(f"Approval TTL must be an integer between 30 and {MAX_TTL} seconds.")
    job = _job_dir(root, task_id)
    if not isinstance(plan_sha256, str) or not plan_sha256:
        raise ValueError("The task has no saved plan hash.")
    issued = _now()
    record = {
        "version": 1,
        "task_id": task_id,
        "plan_sha256": plan_sha256,
        "token": secrets.token_urlsafe(24),
        "issued_at": issued.isoformat(),
        "expires_at": (issued + timedelta(seconds=ttl_seconds)).isoformat(),
    }
    save_json(job / APPROVAL_FILE, record)
    return record


def issue_for_task(root, task_id, ttl_seconds=DEFAULT_TTL):
    """Issue a token for a saved task, reading its reviewed plan hash from disk."""
    job = _job_dir(root, task_id)
    lifecycle = read_json(job / "lifecycle.json") or {}
    return issue(root, task_id, lifecycle.get("plan_sha256"), ttl_seconds)


def consume(root, task_id, plan_sha256):
    """Validate and consume a token. Returns ``(ok, reason)``."""
    try:
        job = _job_dir(root, task_id)
    except (ValueError, FileNotFoundError):
        return False, "invalid-task"
    path = job / APPROVAL_FILE
    try:
        record = read_json(path)
    except (OSError, ValueError):
        return False, "malformed"
    if not isinstance(record, dict):
        return False, "missing"
    if record.get("task_id") != task_id or record.get("plan_sha256") != plan_sha256:
        return False, "plan-changed"
    try:
        expires = datetime.fromisoformat(str(record.get("expires_at")))
    except (TypeError, ValueError):
        return False, "malformed"
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires <= _now():
        try:
            path.unlink()
        except OSError:
            pass
        return False, "expired"
    try:
        path.unlink()
    except OSError:
        return False, "used"
    return True, None
