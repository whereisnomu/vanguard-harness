"""Project-scoped polling for run status and review-only learning."""

import json
import os
import re
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .learning import refresh_project_learning
from .storage import read_json
from .sessions import checkpoint_path


def _project_path(path):
    return os.path.normcase(str(Path(path).resolve()))


def _worker_progress(run_dir, task_id, record):
    """Summarize observed built-in calls without returning their arguments or results."""
    attempt = record.get("attempt")
    if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", task_id)
            or type(attempt) is not int or attempt < 1):
        return None
    path = checkpoint_path(run_dir, task_id, attempt)
    if not path.resolve().is_relative_to(run_dir.resolve()):
        return None
    try:
        checkpoint = read_json(path, {})
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(checkpoint, dict) or checkpoint.get("task_id") != task_id:
        return None
    events = checkpoint.get("events")
    if not isinstance(events, list):
        return None
    calls = [e for e in events if isinstance(e, dict) and isinstance(e.get("tool"), str)]

    def observation(event):
        result = event.get("result")
        if event["tool"] == "run_check" and isinstance(result, dict):
            result = {key: result.get(key) for key in ("code", "output", "timeout")}
        return event["tool"], event.get("args"), event.get("error"), result

    repeated = 0
    if calls:
        last = observation(calls[-1])
        for event in reversed(calls[:-1]):
            if observation(event) != last:
                break
            repeated += 1
    stagnant = checkpoint.get("stagnant_sessions", 0)
    if type(stagnant) is not int or stagnant < 0:
        stagnant = 0
    session = checkpoint.get("session")
    return {"tool_calls": len(calls), "repeated_calls": repeated,
            "context_session": session if type(session) is int and session > 0 else None,
            "stagnant_sessions": stagnant,
            "warning": ("repeated_tool_call" if repeated >= 3 else
                        "stagnant_contexts" if stagnant >= 2 else None)}


def snapshot(runs_root, repo):
    project = _project_path(repo)
    runs = []
    for path in sorted(Path(runs_root).glob("*/state.json")):
        try:
            state = read_json(path, {})
            if not isinstance(state.get("repo"), str) or _project_path(state["repo"]) != project:
                continue
            tasks = state.get("tasks", {})
            records = {key: value for key, value in tasks.items() if isinstance(value, dict)}
            statuses = {key: value.get("status", "unknown") for key, value in records.items()}
            workers = {}
            for key, record in records.items():
                if statuses[key] in ("running", "paused"):
                    progress = _worker_progress(path.parent, key, record)
                    if progress is not None:
                        workers[key] = progress
            runs.append({"run_id": state.get("run_id") or path.parent.name,
                         "status": state.get("status", "unknown"),
                         "tasks": statuses,
                         "progress": {"counts": dict(Counter(statuses.values())), "workers": workers}})
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    return {"project": str(Path(repo).resolve()), "runs": runs}


def decision_states(snapshot_data):
    """Return states that warrant human attention without exposing worker output."""
    attention = {"paused", "failed", "blocked", "interrupted", "approval_required", "review_required"}
    decisions = []
    for run in snapshot_data["runs"]:
        tasks = [{"run_id": run["run_id"], "task_id": key, "status": status}
                 for key, status in run["tasks"].items() if status in attention]
        if tasks:
            decisions.extend(tasks)
        elif run["status"] in attention:
            decisions.append({"run_id": run["run_id"], "task_id": None, "status": run["status"]})
    return decisions


def alert_states(snapshot_data):
    """Return payload-free, stable signals for observed attention and worker stalls."""
    alerts = [{"run_id": row["run_id"], "task_id": row["task_id"],
               "code": "status_" + row["status"], "severity": "warning"}
              for row in decision_states(snapshot_data)]
    for run in snapshot_data["runs"]:
        for task, worker in run.get("progress", {}).get("workers", {}).items():
            for field, threshold, code in (("repeated_calls", 3, "repeated_tool_call"),
                                           ("stagnant_sessions", 2, "stagnant_contexts")):
                count = worker.get(field)
                if type(count) is int and count >= threshold:
                    alerts.append({"run_id": run["run_id"], "task_id": task, "code": code,
                                   "severity": "warning"})
    return sorted(alerts, key=lambda a: (a["run_id"], a["task_id"] or "", a["code"]))


def watch(runs_root, repo, learning_root, *, interval=10, count=1, refresh_learning=False,
          decisions_only=False, alerts_only=False, emit=print):
    if not 1 <= interval <= 3600 or type(count) is not int or count < 0:
        raise ValueError("Interval must be 1..3600 seconds and count must be nonnegative")
    if decisions_only and alerts_only:
        raise ValueError("Select either decisions or alerts")
    previous = None
    consolidated = None
    pending_count = None
    previous_decisions = set()
    previous_alerts = {}
    tick = 0
    while count == 0 or tick < count:
        current = snapshot(runs_root, repo)
        finished = [(run["run_id"], run["status"]) for run in current["runs"]
                    if run["status"] in ("complete", "failed", "paused", "interrupted")]
        if refresh_learning and finished != consolidated:
            report = refresh_project_learning(runs_root, learning_root, repo)
            pending_count = len(report["pending_proposals"])
            consolidated = finished
        if pending_count is not None:
            current["learning"] = {"pending_proposals": pending_count}
        signature = json.dumps(current, sort_keys=True)
        if alerts_only:
            current_alerts = {(a["run_id"], a["task_id"], a["code"]): a for a in alert_states(current)}
            raised = [a for key, a in current_alerts.items() if key not in previous_alerts]
            cleared = [a for key, a in previous_alerts.items() if key not in current_alerts]
            if raised or cleared:
                emit(json.dumps({"raised": raised, "cleared": cleared,
                                 "at": datetime.now(timezone.utc).isoformat()}, ensure_ascii=False))
            previous_alerts = current_alerts
        elif decisions_only:
            decisions = decision_states(current)
            keys = {(d["run_id"], d["task_id"], d["status"]) for d in decisions}
            new = [d for d in decisions if (d["run_id"], d["task_id"], d["status"]) not in previous_decisions]
            if new:
                emit(json.dumps({"decisions": new, "at": datetime.now(timezone.utc).isoformat()},
                                ensure_ascii=False))
            previous_decisions = keys
        else:
            emit(json.dumps({**current, "heartbeat": datetime.now(timezone.utc).isoformat(),
                             "changed": signature != previous}, ensure_ascii=False))
        previous = signature
        tick += 1
        if count == 0 or tick < count:
            time.sleep(interval)
