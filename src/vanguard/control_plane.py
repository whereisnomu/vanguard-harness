"""Versioned launch envelopes, bound to the original durable run."""

import hashlib
import json
import os
import re
from pathlib import PurePosixPath

from .agents import tools_for
from .contracts import safe_relative
from .storage import save_json


def digest(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _paths(paths):
    for path in paths:
        safe_relative(path)
        parts = PurePosixPath(path).parts
        if (path.rstrip("/") != "/".join(parts) or path.endswith("//")
                or any(part.rstrip(" .") != part or re.search(r'[<>|"\x00-\x1f]', part)
                       or re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])", part.split(".")[0])
                       for part in parts)):
            raise ValueError("Invalid envelope allowed_paths")
    return list(paths)


def _number(value, field, minimum, maximum, nullable=False, integer=False):
    if nullable and value is None:
        return value
    types = (int,) if integer else (int, float)
    if type(value) not in types or not minimum <= value <= maximum:
        raise ValueError(f"Invalid envelope {field}")
    return value


def _identifier(value, field):
    if value is not None and (not isinstance(value, str)
                              or not re.fullmatch(r"[\w./:@+-]{1,256}", value)
                              or "://" in value):
        raise ValueError(f"Invalid envelope {field}")
    return value


class RunEnvelopes:
    """Initialize or restore an envelope set under the runner's lock."""

    def __init__(self, root, plan, routes, timeout):
        self.path = root / "envelope.json"
        self.plan, self.routes, self.timeout = plan, routes, timeout
        self.tasks = {}

    def _build(self, state):
        run_id, base = state["run_id"], state["base"]
        if not isinstance(run_id, str) or not re.fullmatch(r"[0-9a-f]{12}", run_id):
            raise ValueError("Invalid envelope run_id")
        if not isinstance(base, str) or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", base):
            raise ValueError("Invalid envelope rollback_target")
        options = self.plan.get("control_plane", {})
        if not isinstance(options, dict) or options.keys() - {"data_class", "max_retries", "max_cost"}:
            raise ValueError("Invalid control_plane options")
        data_class = options.get("data_class", "unclassified")
        if data_class not in ("unclassified", "public", "internal", "confidential", "restricted"):
            raise ValueError("Invalid envelope data_class")
        max_retries = _number(options.get("max_retries"), "max_retries", 0, 1000, True, True)
        max_cost = _number(options.get("max_cost"), "max_cost", 0, 1_000_000, True)
        timeout = _number(self.timeout, "check_timeout_seconds", 0.001, 86400)
        goal_hash, spec_hash = digest(self.plan["goal"]), digest(self.plan["spec"])
        tasks = {}
        for task in self.plan["tasks"]:
            tid = task["id"]
            route = self.routes.get(task.get("role", "implementer"), {})
            backend = _identifier(route.get("backend"), "backend")
            worker_timeout = (route.get("worker_timeout", 900) if backend in ("codex", "hermes")
                              else route.get("api_timeout", timeout))
            budgets = {
                "check_timeout_seconds": timeout,
                "worker_timeout_seconds": _number(worker_timeout, "worker_timeout_seconds", 0.001, 86400),
                "max_retries": max_retries,
                "max_cost": max_cost,
            }
            tasks[tid] = {
                "version": 1, "run_id": run_id, "task_id": tid,
                "goal_sha256": goal_hash, "spec_sha256": spec_hash,
                "risk_tier": (self.plan.get("risk_review") or {}).get("risk", "unassessed"),
                "data_class": data_class, "allowed_paths": _paths(task["paths"]),
                "allowed_tools": (sorted(schema["function"]["name"] for schema in tools_for(task))
                                  if backend == "local" else []),
                "backend": backend, "provider": _identifier(route.get("provider"), "provider"),
                "model": _identifier(route.get("model"), "model"),
                "model_version": _identifier(route.get("model_version"), "model_version"),
                "policy_version": 1, "budgets": budgets, "rollback_target": base,
            }
        if tasks.keys() != state["tasks"].keys():
            raise ValueError("Invalid envelope task identity")
        return {"version": 1, "tasks": tasks}

    def initialize(self, state, *, resume):
        flag = os.environ.get("VANGUARD_CONTROL_PLANE")
        if flag not in (None, "0", "1"):
            raise ValueError("VANGUARD_CONTROL_PLANE must be 0 or 1")
        if not resume:
            if flag == "1":
                saved = self._build(state)
                route_hash = digest(self.routes)
                save_json(self.path, saved)
                state["envelope_sha256"] = digest(saved)
                state["envelope_routes_sha256"] = route_hash
                self.tasks = saved["tasks"]
            return
        if "envelope_sha256" not in state:
            if flag == "1" or self.path.exists():
                raise ValueError("Control plane envelope unavailable for this legacy run")
            return
        if flag == "0":
            raise ValueError("Control plane cannot be switched off for an existing enabled run")
        try:
            if self.path.is_symlink():
                raise ValueError("Invalid control plane envelope file")
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            saved_hash = digest(saved)
        except (OSError, ValueError) as error:
            raise ValueError("Invalid or missing control plane envelope") from error
        if saved_hash != state["envelope_sha256"] or saved_hash != digest(self._build(state)):
            raise ValueError("Control plane envelope does not match run identity, scope or metadata")
        if digest(self.routes) != state.get("envelope_routes_sha256"):
            raise ValueError("Control plane envelope requires the original worker routes")
        self.tasks = saved["tasks"]
