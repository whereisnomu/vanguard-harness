"""Local, project-scoped projections of durable Vanguard runs and events."""

import base64
import hashlib
import json
import os
import re
from pathlib import Path

from .contracts import safe_relative
from .coordination import ProjectCoordinator, project_metadata_dir, repo_identity
from .process import process_alive, process_identity
from .storage import read_json, save_json

RUN_ID = re.compile(r"[a-f0-9]{12}")
TASK_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")
EVENTS = frozenset({
    "goal_updated", "task_started", "task_continued", "task_paused", "task_failed",
    "task_merged", "verification_repair_started", "memory_degraded", "run_finished",
    "coordination_waiting", "coordination_blocked", "coordination_acquired", "coordination_released",
    "integration_blocked", "check_completed", "tool_completed", "context_rollover",
})
STATUSES = frozenset({
    "active", "paused", "completed", "failed", "running", "complete", "blocked",
    "interrupted", "waiting", "pending", "merged", "cancelled", "released", "aborted",
})
MAX_LINE = 1024 * 1024


def _metadata(repo):
    directory = project_metadata_dir(repo)
    if directory is None:
        raise ValueError("A Git project is required")
    return directory


def register_project_run(repo, run_id, run_dir):
    """Publish a local reference before acquiring a lease, including while waiting."""
    if not RUN_ID.fullmatch(run_id):
        raise ValueError("Invalid run ID")
    save_json(_metadata(repo) / "runs" / (run_id + ".json"), {
        "version": 1, "run_id": run_id, "project": repo_identity(repo),
        "run_dir": str(Path(run_dir).resolve()), "pid": os.getpid(),
        "creation_time": process_identity(os.getpid()),
    })


def _runs(repo, legacy_runs_root=None):
    identity = repo_identity(repo)
    directory = _metadata(repo) / "runs"
    found = {}
    for path in sorted(directory.glob("*.json")):
        if not RUN_ID.fullmatch(path.stem):
            continue
        try:
            record = read_json(path, {})
            if record.get("version") != 1 or record.get("project") != identity:
                continue
            run_dir = Path(record["run_dir"])
            if not run_dir.is_absolute():
                continue
            found[path.stem] = (run_dir, record)
        except (OSError, ValueError, TypeError, KeyError):
            continue
    if legacy_runs_root:
        for path in sorted(Path(legacy_runs_root).glob("*/state.json")):
            try:
                state = read_json(path, {})
                run_id = state.get("run_id")
                if (not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id)
                        or run_id in found or not state.get("repo")
                        or repo_identity(state["repo"]) != identity):
                    continue
                found[run_id] = (path.parent, {})
            except (OSError, ValueError, TypeError):
                continue
    return found


def project_view(repo, legacy_runs_root=None):
    runs = []
    claims = {c["run_id"]: c for c in ProjectCoordinator(_metadata(repo), repo).active_claims(refresh=False)}
    for run_id, (directory, registration) in sorted(_runs(repo, legacy_runs_root).items()):
        try:
            state = read_json(directory / "state.json", {})
            coordination = read_json(directory / "coordination.json", {})
            plan = read_json(directory / "plan.json", {})
            if state.get("run_id", run_id) != run_id:
                continue
            source_repo = state.get("repo") or coordination.get("repo")
            if source_repo and repo_identity(source_repo) != repo_identity(repo):
                continue
            status = state.get("status") or coordination.get("status") or "unknown"
            if status == "running" and registration and not process_alive(
                    registration.get("pid"), registration.get("creation_time")):
                status = "interrupted"
            selected = read_json(directory / "runtime.json", {}).get("selected", {})
            worker = {key: selected[key] for key in ("backend", "provider", "model", "version")
                      if isinstance(selected.get(key), str)
                      and re.fullmatch(r"[A-Za-z0-9._:/@+-]{1,160}", selected[key])}
            client = {}
            if directory.parent.name == "runs" and directory.parent.parent.name == ".vanguard":
                identity_path = directory.parent.parent / "jobs" / directory.name / "client-identity.json"
                identity = read_json(identity_path, {})
                for key in ("client", "source", "provider", "provider_source", "model", "model_source"):
                    value = identity.get(key)
                    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9._:/@+-]{1,160}", value):
                        client[key] = value
            tasks = []
            for task in plan.get("tasks", []):
                task_id = task.get("id")
                if not isinstance(task_id, str) or not TASK_ID.fullmatch(task_id):
                    continue
                record = state.get("tasks", {}).get(task_id, {})
                evidence = directory / "evidence" / ("merge-" + task_id + ".json")
                tasks.append({"id": task_id, "title": task.get("title", ""),
                              "status": record.get("status", "pending"),
                              "attempt": record.get("attempt", 0), "blocker_code": record.get("blocker_code"),
                              "paths": task.get("paths", []),
                              "depends_on": task.get("depends_on", []),
                              "merge_evidence": str(evidence) if evidence.is_file() else None})
            runs.append({"run_id": run_id, "status": status, "base": state.get("base"),
                         "integration_head": state.get("integration_head"),
                         "integration_path": state.get("integration_path"), "tasks": tasks,
                         "worker_configuration": worker, "client_identity": client,
                         "paths": coordination.get("paths", []),
                         "lease": ({key: claims[run_id].get(key) for key in
                                   ("owner", "pid", "heartbeat_at", "lease_until")}
                                  if run_id in claims else None),
                         "blocked_by": [c.get("run_id") for c in coordination.get("conflicts", [])]})
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    return {"version": 1, "repo": str(Path(repo).resolve()), "runs": runs}


def _public_event(value, run_id, offset):
    if (not isinstance(value, dict) or not isinstance(value.get("event"), str)
            or value["event"] not in EVENTS):
        return None
    result = {"id": f"{run_id}:{offset}", "run_id": run_id, "event": value["event"]}
    at = value.get("at")
    if isinstance(at, str) and re.fullmatch(r"[0-9T:+.Z-]{10,40}", at):
        result["at"] = at
    task = value.get("task")
    if isinstance(task, str) and TASK_ID.fullmatch(task):
        result["task"] = task
    status = value.get("status")
    if isinstance(status, str) and status in STATUSES:
        result["status"] = status
    attempt = value.get("attempt")
    if type(attempt) is int and attempt >= 0:
        result["attempt"] = attempt
    commit = value.get("commit")
    if isinstance(commit, str) and re.fullmatch(r"[a-f0-9]{40,64}", commit):
        result["commit"] = commit
    if value["event"] == "tool_completed":
        tool = value.get("tool")
        if tool not in ("write_file", "edit_file", "run_check", "save_progress"):
            return None
        result["tool"] = tool
        result["tool_error"] = bool(value.get("error"))
        path = value.get("path")
        if tool in ("write_file", "edit_file") and isinstance(path, str) and len(path) <= 240:
            try:
                result["path"] = safe_relative(path)
            except ValueError:
                pass
    if value["event"] == "check_completed":
        phase = value.get("phase")
        if phase in ("red", "green", "task", "integration", "final", "after_edit"):
            result["phase"] = phase
        for key in ("index", "code"):
            if type(value.get(key)) is int:
                result[key] = value[key]
        result["timeout"] = bool(value.get("timeout"))
    if value["event"] == "context_rollover" and type(value.get("session")) is int:
        result["session"] = value["session"]
    code = value.get("blocker_code")
    if code in ("stale_base", "external_edit", "git_conflict", "acceptance_failed"):
        result["blocker_code"] = code
    return result


def _encode_cursor(identity, offsets):
    payload = json.dumps({"v": 1, "project": identity, "offsets": offsets},
                         separators=(",", ":"), sort_keys=True).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def project_events(repo, cursor=None, limit=50, legacy_runs_root=None):
    """Read complete events. Offsets are per run, so newly discovered runs are included."""
    if type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError("limit must be between 1 and 200")
    identity = hashlib.sha256(repo_identity(repo).encode()).hexdigest()
    offsets = {}
    if cursor:
        try:
            if len(cursor) > 1024 * 1024:
                raise ValueError
            payload = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
            offsets = payload["offsets"]
            if (payload["v"] != 1 or payload["project"] != identity or not isinstance(offsets, dict)
                    or any(not RUN_ID.fullmatch(k) or type(v) is not int or v < 0
                           for k, v in offsets.items())):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            raise ValueError("Invalid cursor or cursor belongs to another project") from None
    events = []
    for run_id, (directory, _) in sorted(_runs(repo, legacy_runs_root).items()):
        path = directory / "events.jsonl"
        try:
            with path.open("rb") as stream:
                offset = offsets.get(run_id, 0)
                if offset > path.stat().st_size:
                    raise ValueError("Event log was truncated; restart with no cursor")
                stream.seek(offset)
                while len(events) < limit:
                    line = stream.readline(MAX_LINE + 1)
                    if len(line) > MAX_LINE:
                        raise ValueError("Event record exceeds the size limit")
                    if not line.endswith(b"\n"):
                        break
                    start = offset
                    offset = stream.tell()
                    offsets[run_id] = offset
                    try:
                        event = _public_event(json.loads(line), run_id, start)
                    except (ValueError, UnicodeError):
                        continue
                    if event:
                        events.append(event)
                if len(events) == limit:
                    break
        except FileNotFoundError:
            continue
    return {"version": 1, "events": events, "cursor": _encode_cursor(identity, offsets)}
