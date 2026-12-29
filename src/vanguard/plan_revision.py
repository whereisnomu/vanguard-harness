"""Create a separately reviewed plan revision without modifying the original."""

import hashlib
import json
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

from .contracts import validate
from .process import git
from .storage import save_json, write_bytes


def read_document(path):
    with Path(path).open("rb") as stream:
        content = stream.read(2 * 1024 * 1024 + 1)
    if len(content) > 2 * 1024 * 1024:
        raise ValueError("JSON document exceeds 2 MiB")
    return json.loads(content.decode("utf-8-sig"))


def plan_hash(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def describe_changes(parent, candidate):
    """Summarize review-relevant changes without modifying either plan."""
    before = {task["id"]: task for task in parent["tasks"]}
    after = {task["id"]: task for task in candidate["tasks"]}
    return {"fields": sorted(key for key in set(parent) | set(candidate)
                             if key not in ("tasks", "revision") and parent.get(key) != candidate.get(key)),
            "tasks_added": sorted(after.keys() - before.keys()),
            "tasks_removed": sorted(before.keys() - after.keys()),
            "tasks_changed": sorted(key for key in before.keys() & after.keys() if before[key] != after[key])}


def revise_plan(parent, candidate, reason, evidence):
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 2000:
        raise ValueError("A bounded revision reason is required")
    if (not isinstance(evidence, list) or not 1 <= len(evidence) <= 20
            or any(not isinstance(item, str) or not item.strip() or len(item) > 500 for item in evidence)):
        raise ValueError("Provide 1..20 bounded evidence references")
    original = deepcopy(parent)
    revised = deepcopy(candidate)
    if not isinstance(original, dict) or not isinstance(revised, dict):
        raise ValueError("Parent and candidate must be plan objects")
    validate(deepcopy(original))
    # A revision must change the plan itself, not just its history.
    original_body = {k: v for k, v in original.items() if k != "revision"}
    revised.pop("revision", None)
    if original_body == revised:
        raise ValueError("Candidate does not change the plan")
    revised = validate(revised)
    risk = revised.get("risk_review") or {"risk": "unassessed"}
    revised["risk_review"] = {**risk, "human_gate_required": True}
    revised["revision"] = {"version": 1, "parent_sha256": plan_hash(original),
                           "reason": reason.strip(), "evidence": list(evidence),
                           "changes": describe_changes(original_body, revised)}
    return validate(revised)


def bind_revision_goal(parent, revised, store, repo=None):
    """Keep legacy plans usable and link goal-aware revisions to a fresh goal."""
    snapshot = parent.get("goal") or {}
    if not snapshot.get("id"):
        return revised
    revised = store.fork_revision(snapshot, revised, repo)
    fields = revised["revision"]["changes"]["fields"]
    if "goal" not in fields:
        fields.append("goal")
        fields.sort()
    return revised


def prepare_revision(parent_job, candidate, reason, evidence):
    """Persist a new planned job. Never alter or start the parent run."""
    parent_job = Path(parent_job).resolve()
    lifecycle = json.loads((parent_job / "lifecycle.json").read_text(encoding="utf-8-sig"))
    plan_bytes = (parent_job / "plan.json").read_bytes()
    if hashlib.sha256(plan_bytes).hexdigest() != lifecycle.get("plan_sha256"):
        raise ValueError("Parent plan changed after preparation")
    repo = Path(lifecycle["repo"]).resolve()
    head = git(repo, "rev-parse", "HEAD")
    if head != lifecycle.get("base_head") or git(repo, "status", "--porcelain"):
        raise ValueError("Revision requires the same clean base; prepare a fresh plan for a changed base")
    parent = json.loads(plan_bytes)
    revised = revise_plan(parent, candidate, reason, evidence)
    if (parent.get("goal") or {}).get("id"):
        from .goals import GoalStore

        revised = bind_revision_goal(parent, revised, GoalStore(parent_job.parent.parent / "goals"), repo)
    job = parent_job.parent / uuid.uuid4().hex[:12]
    job.mkdir(parents=False, exist_ok=False)
    save_json(job / "plan.json", revised)
    write_bytes(job / "request.md", ("Revision of " + parent_job.name + "\n\n" + reason.strip() + "\n").encode())
    now = datetime.now(timezone.utc).isoformat()
    new = {"version": 1, "job_id": job.name, "repo": str(repo), "goal": revised["goal"],
           "base_head": head, "plan_sha256": hashlib.sha256((job / "plan.json").read_bytes()).hexdigest(),
           "backend": lifecycle.get("backend"), "model": lifecycle.get("model"), "phase": "planned",
           "parent_task_id": parent_job.name, "created_at": now, "updated_at": now,
           "stages": [{"id": name, "status": status, "artifact": artifact}
                      for name, status, artifact in (
                          ("discovery", "complete", "request.md"), ("design", "complete", "plan.json:spec"),
                          ("prototype", "required" if (revised.get("prototype") or {}).get("needed") else "not_required", ""),
                          ("decomposition", "complete", "plan.json:tasks"), ("implementation", "pending", ""),
                          ("verification", "pending", ""), ("security_review", "review_required", ""),
                          ("release", "review_required", ""), ("maintenance", "pending", ""))]}
    save_json(job / "lifecycle.json", new)
    return job, revised
