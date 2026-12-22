"""Bounded, non-authoritative stop evidence for a durable run."""

import json
from pathlib import Path

from .sessions import UncertainAction, WorkPaused


REASONS = frozenset({
    "user_pause", "budget_or_stagnation", "timeout", "uncertain_effect",
    "unexpected_failure", "unknown",
})
STATUSES = frozenset({"paused", "failed", "interrupted", "blocked"})
NEXT_ACTIONS = frozenset({"resume_task", "resume_run", "inspect_task",
                          "inspect_run", "inspect_dependencies"})
ERROR_TYPES = frozenset({None, "work_paused", "uncertain_action", "check_timeout",
                         "check_failure", "keyboard_interrupt", "exception"})


class ObservedFailure(ValueError):
    """An observed check failure with a safe, typed diagnostic classification."""

    def __init__(self, message, reason="unexpected_failure", error_type="check_failure"):
        super().__init__(message)
        if reason not in REASONS or error_type not in ERROR_TYPES:
            raise ValueError("Invalid observed failure classification")
        self.stop_reason = reason
        self.stop_error_type = error_type


def classify_exception(error, *, interrupted_by_wait=False):
    """Return a fixed reason and safe type without retaining exception text."""
    if isinstance(error, ObservedFailure):
        return error.stop_reason, error.stop_error_type
    if isinstance(error, UncertainAction):
        return "uncertain_effect", "uncertain_action"
    if isinstance(error, WorkPaused):
        reason = getattr(error, "reason_code", None)
        return (reason if reason in REASONS else "unknown"), "work_paused"
    if isinstance(error, KeyboardInterrupt):
        return ("user_pause" if interrupted_by_wait else "unknown"), "keyboard_interrupt"
    return "unexpected_failure", "exception"


def classify_check(result):
    """Classify a non-passing check using only its structured timeout bit."""
    if isinstance(result, dict) and result.get("timeout") is True:
        return "timeout", "check_timeout"
    return "unexpected_failure", "check_failure"


def record(root, state, *, scope, task_id=None, attempt=None, status, reason,
           next_action, error_type=None):
    """Append one bounded JSONL record; callers treat I/O errors as diagnostic-only."""
    if scope not in ("task", "run") or status not in STATUSES or reason not in REASONS:
        raise ValueError("Invalid stop record")
    if next_action not in NEXT_ACTIONS or error_type not in ERROR_TYPES:
        raise ValueError("Invalid stop record metadata")
    if scope == "task":
        if not isinstance(task_id, str) or not task_id or "\n" in task_id or "\r" in task_id:
            raise ValueError("Invalid stop task id")
    elif task_id is not None:
        raise ValueError("Run stop cannot carry a task id")
    if scope == "task" and (type(attempt) is not int or attempt < 0):
        raise ValueError("Invalid task stop attempt")
    if scope == "run" and attempt is not None:
        raise ValueError("Run stop attempt must be null")
    value = {"version": 1, "run_id": state["run_id"], "scope": scope,
             "attempt": attempt, "status": status, "reason": reason,
             "next_action": next_action, "error_type": error_type}
    if scope == "task":
        value["task_id"] = task_id
    payload = json.dumps(value, ensure_ascii=True, separators=(",", ":"))
    if len(payload.encode("utf-8")) > 480:
        raise ValueError("Stop record exceeds bounded size")
    path = Path(root) / "stop-reasons.jsonl"
    with path.open("a", encoding="utf-8", newline="\n") as output:
        output.write(payload + "\n")


def append_best_effort(root, state, **fields):
    """Diagnostic writes never replace the observed task/run outcome."""
    try:
        record(root, state, **fields)
    except (OSError, ValueError, TypeError, KeyError):
        return False
    return True
