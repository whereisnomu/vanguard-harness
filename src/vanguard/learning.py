"""Project-scoped, evidence-backed improvement proposals from durable runs.

The analyzer never edits trusted instructions. It promotes a lesson to project
memory only after an explicit review, and always keeps its run evidence pointer.
"""

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from .memory import Memory
from .storage import save_json, write_bytes

MIN_REPEATED_RUNS = 2
MAX_REPORT_RUNS = 100
MAX_PROPOSAL_EVIDENCE = 50
ALLOWED_KINDS = {"context-budget", "acceptance-check", "write-scope",
                 "worker-or-integration", "paused-work"}


def _project_id(repo):
    value = str(Path(repo).resolve()).casefold()
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def project_learning_dir(learning_root, repo):
    return Path(learning_root).resolve() / _project_id(repo)


def _same_path(left, right):
    try:
        return Path(left).resolve().as_posix().casefold() == Path(right).resolve().as_posix().casefold()
    except (OSError, TypeError, ValueError):
        return False


def _failure_kind(error):
    value = str(error).casefold()
    if any(word in value for word in ("context", "window", "budget", "prompt too long")):
        return "context-budget"
    if any(word in value for word in ("acceptance check", "check failed", "red gate")):
        return "acceptance-check"
    if "scope" in value or "out-of-scope" in value:
        return "write-scope"
    return "worker-or-integration"


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _task_titles(plan):
    if not isinstance(plan, dict) or not isinstance(plan.get("tasks", []), list):
        return {}
    return {task.get("id"): task.get("title", task.get("id", "unknown task"))
            for task in plan.get("tasks", []) if isinstance(task, dict)}


def _events(path):
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    result = []
    for line in lines:
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            result.append(value)
    return result


def _suggestion(kind):
    if kind == "context-budget":
        return ("Review the saved task handoff and split the task or adjust its measured context budget; "
                "do not drop specification or checkpoint content to force a fit.")
    if kind == "acceptance-check":
        return ("Reproduce the named task's acceptance checks and inspect their saved evidence before retrying; "
                "change the implementation or check only after identifying the cause.")
    if kind == "write-scope":
        return ("Review the declared writable paths and the task diff before retrying; narrow the change or "
                "correct the task scope based on the saved evidence.")
    return ("Inspect the task checkpoint and event evidence before retrying; record the confirmed cause "
            "rather than repeating the same attempt.")


def _proposal_id(signal_key):
    return hashlib.sha256(signal_key.encode("utf-8")).hexdigest()[:16]


def refresh_project_learning(runs_root, learning_root, repo):
    """Summarize one project's runs and maintain review-only repeated-signal proposals."""
    repo = Path(repo).resolve()
    runs_root = Path(runs_root).resolve()
    project_dir = project_learning_dir(learning_root, repo)
    proposals_dir = project_dir / "proposals"
    proposals_dir.mkdir(parents=True, exist_ok=True)
    findings = {}
    runs = []
    run_mtimes = {}
    metrics = {"runs": 0, "complete": 0, "failed": 0, "paused": 0, "interrupted": 0, "running": 0,
               "context_rollovers": 0, "failed_tasks": 0, "paused_tasks": 0}
    warnings = []

    for state_path in sorted(runs_root.glob("*/state.json")):
        state = _read_json(state_path)
        if not isinstance(state, dict) or not isinstance(state.get("repo"), str):
            continue
        if not _same_path(state["repo"], repo):
            continue
        run_id = str(state.get("run_id") or state_path.parent.name)
        plan = _read_json(state_path.parent / "plan.json") or {}
        titles = _task_titles(plan)
        event_path = state_path.parent / "events.jsonl"
        events = _events(event_path)
        rollovers = sum(event.get("event") == "context_rollover" for event in events)
        status = state.get("status", "unknown")
        metrics["runs"] += 1
        if status in metrics:
            metrics[status] += 1
        metrics["context_rollovers"] += rollovers
        # Goal transitions reuse these names but do not identify a task.
        event_failures = [event for event in events
                          if event.get("event") in ("task_failed", "task_paused") and event.get("task")]
        # Use state only when the journal has no task-level failures or pauses.
        if not event_failures:
            for task_id, record in (state.get("tasks", {}) if isinstance(state.get("tasks", {}), dict) else {}).items():
                if record.get("status") in ("failed", "paused"):
                    event_failures.append({"event": "task_paused" if record["status"] == "paused" else "task_failed",
                                           "task": task_id, "error": record.get("error", "")})

        failed_ids, paused_ids = set(), set()
        for event in event_failures:
            task_id = str(event.get("task", "unknown"))
            event_type = event.get("event")
            kind = _failure_kind(event.get("error", event.get("reason", "")))
            title = str(titles.get(task_id, task_id)).strip()[:200] or task_id
            if kind == "worker-or-integration" and event_type == "task_paused":
                kind = "paused-work"
            key = f"{kind}\0{title.casefold()}"
            finding = findings.setdefault(key, {"kind": kind, "task": title, "runs": {}})
            finding["runs"].setdefault(run_id, {
                "run_id": run_id,
                "task_id": task_id,
                "state": str(state_path),
                "events": str(event_path) if event_path.exists() else None,
            })
            if event_type == "task_failed":
                failed_ids.add(task_id)
            else:
                paused_ids.add(task_id)
        metrics["failed_tasks"] += len(failed_ids)
        metrics["paused_tasks"] += len(paused_ids)
        runs.append({"run_id": run_id, "status": status, "context_rollovers": rollovers,
                     "failed_tasks": len(failed_ids), "paused_tasks": len(paused_ids)})
        run_mtimes[run_id] = state_path.stat().st_mtime

    repeated = []
    for key, finding in sorted(findings.items()):
        evidence = list(finding["runs"].values())
        if len(evidence) < MIN_REPEATED_RUNS:
            continue
        proposal_id = _proposal_id(key)
        path = proposals_dir / f"{proposal_id}.json"
        proposal = _read_json(path) if path.exists() else None
        is_new = not isinstance(proposal, dict)
        if is_new:
            proposal = {"id": proposal_id, "project": str(repo), "status": "needs-human-review",
                        "signal": {"kind": finding["kind"], "task": finding["task"]},
                        "lesson": _suggestion(finding["kind"]),
                        "created_at": datetime.now(timezone.utc).isoformat(), "evidence": []}
        if not _same_path(proposal.get("project", ""), repo):
            warnings.append(f"Proposal {proposal_id} has a project mismatch and was left untouched")
            continue
        proposal_changed = False
        if proposal.get("status") == "needs-human-review":
            expected_signal = {"kind": finding["kind"], "task": finding["task"]}
            expected_lesson = _suggestion(finding["kind"])
            if proposal.get("signal") != expected_signal or proposal.get("lesson") != expected_lesson:
                proposal["signal"] = expected_signal
                proposal["lesson"] = expected_lesson
                proposal_changed = True
        existing_evidence = proposal.get("evidence", [])
        by_run = {row.get("run_id"): row for row in existing_evidence if isinstance(row, dict)}
        by_run.update({row["run_id"]: row for row in evidence})
        combined = [by_run[run_id] for run_id in sorted(by_run)]
        changed = combined != existing_evidence or is_new or proposal_changed
        proposal["evidence_total"] = len(combined)
        proposal["evidence"] = combined[-MAX_PROPOSAL_EVIDENCE:]
        if changed:
            proposal["updated_at"] = datetime.now(timezone.utc).isoformat()
            save_json(path, proposal)
        repeated.append({"id": proposal_id, "kind": finding["kind"], "task": finding["task"],
                         "lesson": proposal["lesson"], "evidence": proposal["evidence"],
                         "runs": proposal["evidence_total"], "status": proposal["status"]})

    all_proposals = []
    for path in sorted(proposals_dir.glob("*.json")):
        proposal = _read_json(path)
        if isinstance(proposal, dict) and _same_path(proposal.get("project", ""), repo):
            all_proposals.append({"id": proposal.get("id"), "status": proposal.get("status"),
                                  "signal": proposal.get("signal"), "lesson": proposal.get("lesson"),
                                  "evidence_total": proposal.get("evidence_total", 0),
                                  "evidence": proposal.get("evidence", [])})
    report = {"version": 1, "project": str(repo), "runs_root": str(runs_root),
              "generated_at": datetime.now(timezone.utc).isoformat(), "metrics": metrics,
              "runs": sorted(runs, key=lambda row: run_mtimes.get(row["run_id"], 0))[-MAX_REPORT_RUNS:],
              "repeated_signals": repeated,
              "pending_proposals": [item for item in all_proposals if item.get("status") == "needs-human-review"],
              "proposals": all_proposals, "warnings": warnings,
              "policy": "Repeated evidence creates a review proposal only. Trusted skills and source are never auto-edited."}
    save_json(project_dir / "REPORT.json", report)
    lines = ["# Vanguard learning report", "", f"Project: `{repo}`", "",
             f"Runs: {metrics['runs']} (complete {metrics['complete']}, failed {metrics['failed']}, "
             f"paused {metrics['paused']}, interrupted {metrics['interrupted']}, running {metrics['running']})",
             f"Context rollovers: {metrics['context_rollovers']}",
             f"Failed tasks: {metrics['failed_tasks']}; paused tasks: {metrics['paused_tasks']}", "",
             "## Repeated signals", ""]
    if repeated:
        for item in repeated:
            lines.extend([f"- `{item['id']}` — {item['task']} / {item['kind']}: "
                          f"{item['runs']} runs, {item['status']}",
                          f"  Предложение: {item['lesson']}"])
    else:
        lines.append("No signal has repeated across two separate runs yet.")
    lines.extend(["", "Proposals require review; no trusted instructions were changed.", ""])
    write_bytes(project_dir / "REPORT.md", "\n".join(lines).encode("utf-8"))
    return report


def review_learning(learning_root, repo, memory_path, proposal_id, decision):
    """Approve a reviewed lesson into project memory, or reject it without promotion."""
    if not re.fullmatch(r"[a-f0-9]{16}", proposal_id or ""):
        raise ValueError("Invalid learning proposal ID")
    if decision not in ("approve", "reject"):
        raise ValueError("Decision must be approve or reject")
    repo = Path(repo).resolve()
    path = project_learning_dir(learning_root, repo) / "proposals" / f"{proposal_id}.json"
    proposal = _read_json(path)
    if not isinstance(proposal, dict):
        raise ValueError(f"Learning proposal not found: {proposal_id}")
    if not isinstance(proposal.get("project"), str) or not _same_path(proposal["project"], repo):
        raise ValueError("Learning proposal does not belong to this project")
    if proposal.get("status") != "needs-human-review":
        raise ValueError("Learning proposal was already reviewed")
    signal = proposal.get("signal")
    if (not isinstance(signal, dict) or signal.get("kind") not in ALLOWED_KINDS
            or not isinstance(signal.get("task"), str) or not 1 <= len(signal["task"]) <= 200
            or proposal.get("lesson") != _suggestion(signal["kind"])):
        raise ValueError("Learning proposal content is invalid or was changed; regenerate it before review")
    evidence = proposal.get("evidence", [])
    if not isinstance(evidence, list) or any(not isinstance(row, dict) for row in evidence):
        raise ValueError("Learning proposal evidence is missing or incomplete")
    run_ids = {row.get("run_id") for row in evidence if isinstance(row, dict)}
    if len(run_ids) < MIN_REPEATED_RUNS:
        raise ValueError("Learning proposal evidence is missing or incomplete")
    for row in evidence:
        if not all(isinstance(row.get(key), str) and row[key] for key in ("run_id", "task_id", "state")):
            raise ValueError("Learning proposal evidence is missing, changed or belongs to another task")
        state_path = Path(row.get("state", ""))
        state = _read_json(state_path)
        plan = _read_json(state_path.parent / "plan.json") or {}
        if (state_path.name != "state.json" or not isinstance(state, dict)
                or not isinstance(state.get("repo"), str) or not _same_path(state["repo"], repo)
                or row.get("run_id") != str(state.get("run_id") or state_path.parent.name)
                or _task_titles(plan).get(row.get("task_id")) != signal["task"]):
            raise ValueError("Learning proposal evidence is missing, changed or belongs to another task")
        event_path = row.get("events")
        if event_path is not None and (not _same_path(event_path, state_path.parent / "events.jsonl")
                                       or not Path(event_path).is_file()):
            raise ValueError("Learning proposal event evidence is missing or changed")
        observed_kinds = set()
        for event in (_events(event_path) if event_path else []):
            if event.get("task") != row["task_id"] or event.get("event") not in ("task_failed", "task_paused"):
                continue
            observed = _failure_kind(event.get("error", event.get("reason", "")))
            if observed == "worker-or-integration" and event["event"] == "task_paused":
                observed = "paused-work"
            observed_kinds.add(observed)
        if not observed_kinds:
            task_records = state.get("tasks", {})
            record = task_records.get(row["task_id"], {}) if isinstance(task_records, dict) else {}
            record = record if isinstance(record, dict) else {}
            if record.get("status") in ("failed", "paused"):
                observed = _failure_kind(record.get("error", ""))
                observed_kinds.add("paused-work" if observed == "worker-or-integration"
                                   and record["status"] == "paused" else observed)
        if signal["kind"] not in observed_kinds:
            raise ValueError("Learning proposal signal is not supported by its run evidence")
    proposal["status"] = "approved" if decision == "approve" else "rejected"
    proposal["reviewed_at"] = datetime.now(timezone.utc).isoformat()
    if decision == "approve":
        title = signal["task"]
        lesson = f"Previous runs repeatedly observed {signal.get('kind', 'a failure')} for {title}. " \
                 f"Reviewed project lesson: {proposal['lesson']}"
        Memory(memory_path).put(f"learning:{proposal_id}", str(repo), lesson, str(path),
                                kind="approved-learning")
    save_json(path, proposal)
    return proposal
