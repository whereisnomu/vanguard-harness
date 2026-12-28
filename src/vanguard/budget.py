"""Durable, cooperative run limits and stop requests."""

import hashlib
import json
import math
import time
import uuid
from pathlib import Path
from threading import Lock

from .sessions import WorkPaused
from .storage import read_json, save_json


def validate_budget(settings):
    settings = settings or {}
    if not isinstance(settings, dict) or set(settings) - {
        "max_seconds", "max_steps", "max_cost", "role_max_steps", "role_max_cost",
        "verification_check_seconds",
    }:
        raise ValueError("Invalid execution_budget settings")
    for key, value in settings.items():
        if key == "role_max_steps":
            valid = (isinstance(value, dict) and not set(value) - {"researcher", "implementer", "reviewer"}
                     and all(type(n) is int and n > 0 for n in value.values()))
        elif key == "role_max_cost":
            valid = (isinstance(value, dict) and not set(value) - {"researcher", "implementer", "reviewer"}
                     and all(type(n) in (int, float) and math.isfinite(n) and n > 0
                             for n in value.values()))
        elif key == "max_steps":
            valid = type(value) is int and value > 0
        else:
            valid = type(value) in (int, float) and math.isfinite(value) and value > 0
        if not valid:
            raise ValueError(f"{key} must be a positive finite number")
    return dict(settings)


def request_stop(directory):
    root = Path(directory).resolve()
    if not root.is_dir():
        raise ValueError("Run directory does not exist")
    record = {"id": uuid.uuid4().hex, "requested_at": time.time()}
    save_json(root / "stop-request.json", record)
    return record


class RunBudget:
    def __init__(self, directory, settings=None, *, resume=False, clock=time.time):
        self.root = Path(directory)
        self.settings = validate_budget(settings)
        self.clock, self.lock = clock, Lock()
        self.path = self.root / "budget.json"
        stop = read_json(self.root / "stop-request.json", {})
        saved = read_json(self.path)
        if saved is not None:
            if not resume or saved["settings"] != self.settings:
                raise ValueError("Run budget changed or already exists")
            self.data = saved
        else:
            if resume and self.settings:
                raise ValueError("Legacy run has no budget history; start a new run to enable limits")
            now = clock()
            self.data = {"version": 1, "settings": self.settings, "started": now,
                         "last_seen": now, "steps": 0, "acknowledged_stop": None}
        if resume:
            self.data["acknowledged_stop"] = stop.get("id")
        save_json(self.path, self.data)

    def remaining(self):
        seconds = self.settings.get("max_seconds")
        if seconds is None:
            return None
        now = max(self.clock(), self.data["last_seen"])
        return max(0, seconds - (now - self.data["started"]))

    def repair_seconds(self, reserve, required_steps=0):
        """Return the free time for a repair, preserving mandatory verification."""
        if not math.isfinite(reserve) or reserve < 0 or required_steps < 0:
            raise ValueError("Invalid verification reserve")
        with self.lock:
            self._check()
            limit = self.settings.get("max_steps")
            if limit is not None and limit - self.data["steps"] <= required_steps:
                raise WorkPaused("Only mandatory verification steps remain")
            remaining = self.remaining()
            if remaining is None:
                return None
            if remaining <= reserve:
                raise WorkPaused("Only mandatory verification time remains")
            return remaining - reserve

    def _check(self):
        stop = read_json(self.root / "stop-request.json", {})
        if stop.get("id") and stop["id"] != self.data["acknowledged_stop"]:
            raise WorkPaused("Run stop requested; resume explicitly to continue")
        remaining = self.remaining()
        if remaining is not None and remaining <= 0:
            raise WorkPaused("Run time budget exhausted")

    def check(self):
        with self.lock:
            self._check()

    def stopped(self):
        try:
            self.check()
        except WorkPaused:
            return True
        return False

    def take(self, kind, role=None):
        with self.lock:
            self._check()
            if not self.settings:
                return
            limit = self.settings.get("max_steps")
            if limit is not None and self.data["steps"] >= limit:
                raise WorkPaused("Run step budget exhausted")
            role_limit = self.settings.get("role_max_steps", {}).get(role)
            role_steps = self.data.get("role_steps", {})
            if role_limit is not None and role_steps.get(role, 0) >= role_limit:
                raise WorkPaused(f"{role} step budget exhausted")
            self.data["steps"] += 1
            if role_limit is not None:
                self.data.setdefault("role_steps", {})[role] = role_steps.get(role, 0) + 1
            self.data["last_seen"] = max(self.clock(), self.data["last_seen"])
            self.data["last_step"] = kind
            save_json(self.path, self.data)


def budget_report(directory):
    """Report observed spend and configured limits without making model calls."""
    from .dispatch_evidence import dispatch_totals, read_dispatch_rows

    root = Path(directory).resolve()
    state = json.loads((root / "state.json").read_text(encoding="utf-8"))
    plan = json.loads((root / "plan.json").read_text(encoding="utf-8"))
    fingerprint = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
    if state.get("plan_hash") != fingerprint:
        raise ValueError("Saved plan fingerprint does not match run state")
    saved = json.loads((root / "budget.json").read_text(encoding="utf-8"))
    settings = validate_budget(saved["settings"])
    journal = root / "dispatch.jsonl"
    available = journal.is_file()
    rows = read_dispatch_rows(journal, state) if available else []
    if not available and state.get("dispatch_journal_version"):
        raise ValueError("Saved dispatch journal is missing")

    def summary(selected, limit):
        totals = dispatch_totals(selected) if available else None
        if totals is None or not totals["complete"] or state.get("dispatch_cost", {}).get("journal_write_failed"):
            status = "unknown"
        elif limit is None:
            status = "unlimited"
        elif (totals["known_usd"] or 0) >= limit:
            status = "exhausted"
        else:
            status = "within_limit"
        return {"limit_usd": limit, "known_usd": totals["known_usd"] if totals else None,
                "unknown_calls": totals["unknown_calls"] if totals else None, "status": status}

    roles = {}
    for role in ("implementer", "researcher", "reviewer"):
        ids = {task["id"] for task in plan["tasks"] if task.get("role", "implementer") == role}
        roles[role] = summary([row for row in rows if row["task_id"] in ids],
                              settings.get("role_max_cost", {}).get(role))
    return {"schema_version": 1, "dispatch_available": available,
            "run": summary(rows, settings.get("max_cost")), "roles": roles,
            "note": "Only observed billable calls are counted. A started call may exceed a limit."}
