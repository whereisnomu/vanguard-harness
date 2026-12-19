"""Project-scoped polling for run status and review-only learning."""

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from .learning import refresh_project_learning
from .storage import read_json


def _project_path(path):
    return os.path.normcase(str(Path(path).resolve()))


def snapshot(runs_root, repo):
    project = _project_path(repo)
    runs = []
    for path in sorted(Path(runs_root).glob("*/state.json")):
        try:
            state = read_json(path, {})
            if not isinstance(state.get("repo"), str) or _project_path(state["repo"]) != project:
                continue
            tasks = state.get("tasks", {})
            runs.append({"run_id": state.get("run_id") or path.parent.name,
                         "status": state.get("status", "unknown"),
                         "tasks": {key: value.get("status", "unknown") for key, value in tasks.items()
                                   if isinstance(value, dict)}})
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    return {"project": str(Path(repo).resolve()), "runs": runs}


def watch(runs_root, repo, learning_root, *, interval=10, count=1, refresh_learning=False, emit=print):
    if not 1 <= interval <= 3600 or type(count) is not int or count < 0:
        raise ValueError("Interval must be 1..3600 seconds and count must be nonnegative")
    previous = None
    consolidated = None
    pending_count = None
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
        emit(json.dumps({**current, "heartbeat": datetime.now(timezone.utc).isoformat(),
                         "changed": signature != previous}, ensure_ascii=False))
        previous = signature
        tick += 1
        if count == 0 or tick < count:
            time.sleep(interval)
