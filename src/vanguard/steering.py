"""Durable, attempt-scoped instructions for a running built-in worker."""

import uuid
from datetime import datetime, timezone
from pathlib import Path

from .coordination import FileLock
from .profiles import HTTP_BACKENDS
from .redact import redact, secrets_from_environ
from .requirements_formalizer import require_ready
from .storage import read_json, save_json


def _queue_path(run_dir, task, attempt):
    if not isinstance(task, str) or not task or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for c in task):
        raise ValueError("Invalid task ID")
    if type(attempt) is not int or attempt < 1:
        raise ValueError("Invalid attempt")
    return Path(run_dir) / "steering" / f"{task}-{attempt}.json"


def enqueue(run_dir, task, message):
    if not isinstance(message, str) or not message.strip() or len(message) > 2000:
        raise ValueError("Steering must contain 1 to 2000 characters")
    state = read_json(Path(run_dir) / "state.json", {})
    record = state.get("tasks", {}).get(task, {})
    if record.get("status") != "running":
        raise ValueError("Task is not running")
    plan = read_json(Path(run_dir) / "plan.json", {})
    spec = next((item for item in plan.get("tasks", []) if item["id"] == task), None)
    runtime = read_json(Path(run_dir) / "runtime.json", {})
    role = (spec or {}).get("role", "implementer")
    route = runtime.get("routes", {}).get(role) or runtime.get("selected", {})
    backend = runtime.get("worker_backends", {}).get(role, route.get("backend"))
    if not spec or backend not in HTTP_BACKENDS:
        raise ValueError("Live steering requires a built-in local worker")
    require_ready(message)
    path = _queue_path(run_dir, task, record.get("attempt"))
    item = {"id": uuid.uuid4().hex, "at": datetime.now(timezone.utc).isoformat(),
            "message": redact(message.strip(), secrets_from_environ())}
    with FileLock(path.with_suffix(".lock"), blocking=True):
        latest = read_json(Path(run_dir) / "state.json", {}).get("tasks", {}).get(task, {})
        if latest.get("status") != "running" or latest.get("attempt") != record.get("attempt"):
            raise ValueError("Task is no longer running in this attempt")
        items = read_json(path, [])
        if len(items) >= 100:
            raise ValueError("Steering queue limit reached")
        save_json(path, [*items, item])
    return item


def pending(run_dir, task, attempt):
    return read_json(_queue_path(run_dir, task, attempt), [])


def deliver(session, run_dir, task, attempt):
    seen = set(session.data.get("steering_ids", []))
    items = [item for item in pending(run_dir, task, attempt) if item["id"] not in seen]
    for item in items:
        session.data["messages"].append({"role": "user", "content":
            "User clarification for the current task. The original specification and permissions remain in force.\n"
            + item["message"]})
    if items:
        session.data["steering_ids"] = [*session.data.get("steering_ids", []), *(item["id"] for item in items)]
        session.data.setdefault("steering_messages", []).extend(item["message"] for item in items)
        session.save()
    return bool(items)


def restore(session):
    for message in session.data.get("steering_messages", []):
        session.data["messages"].append({"role": "user", "content":
            "User clarification for the current task. The original specification and permissions remain in force.\n"
            + message})
