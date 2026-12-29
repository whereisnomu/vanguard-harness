"""Client-independent, project-scoped goals for requests and controller runs."""

import hashlib
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .coordination import FileLock
from .redact import redact, secrets_from_environ
from .storage import read_json, save_json

_ID = re.compile(r"[0-9a-f]{12}")
_STATUSES = ("active", "paused", "completed", "failed")
MAX_REQUEST = 1024 * 1024


def _now():
    return datetime.now(timezone.utc).isoformat()


def ensure_goal(jobs_dir, repo, request, decision):
    """Reuse an intake goal or create one for direct controller callers."""
    store = GoalStore(Path(jobs_dir).parent / "goals")
    objective = (decision or {}).get("objective", request).strip()
    goal_id = (decision or {}).get("goal_id")
    if goal_id:
        goal = store.get(goal_id, repo)
        if not store.matches(goal, objective):
            raise ValueError("Goal objective does not match the request")
    else:
        goal = store.create(repo, objective)
    return store, goal["id"]


def audit_goal(jobs_dir, repo, request=None, goal_id=None):
    """Create or reuse a goal for a read-only audit without changing the project."""
    from .requirements_formalizer import formalize

    store = GoalStore(Path(jobs_dir).parent / "goals")
    if not request or not request.strip():
        request = store.get(goal_id, repo)["request"] if goal_id else "Inspect the Git project read-only"
    objective = formalize(request)["objective"]
    _, goal_id = ensure_goal(jobs_dir, repo, objective, {"objective": objective, "goal_id": goal_id})
    return goal_id


class GoalStore:
    """Keep goal identity outside client sessions and model-generated plans."""

    def __init__(self, directory):
        self.directory = Path(directory).resolve()

    def _path(self, goal_id):
        if not isinstance(goal_id, str) or not _ID.fullmatch(goal_id):
            raise ValueError("Invalid goal ID")
        path = self.directory / f"{goal_id}.json"
        if path.is_symlink() or path.resolve().parent != self.directory:
            raise ValueError("Unsafe goal path")
        return path

    @staticmethod
    def matches(goal, request):
        """Compare the full request, including for goals saved before request was added."""
        return goal.get("request", goal["objective"]) == request.strip()

    def create(self, repo, objective, *, goal_id=None, parent_goal_id=None):
        if not isinstance(objective, str) or not objective.strip():
            raise ValueError("Goal objective is required")
        if redact(objective, secrets_from_environ()) != objective:
            raise ValueError("Remove secrets from the goal objective")
        objective = objective.strip()
        if len(objective) > MAX_REQUEST:
            raise ValueError("Goal request exceeds the size limit")
        goal_id = goal_id or uuid.uuid4().hex[:12]
        path = self._path(goal_id)
        if path.exists():
            raise ValueError("Goal ID collision; retry")
        goal = {"version": 1, "id": goal_id, "repo": str(Path(repo).expanduser().resolve()),
                "objective": objective[:4000], "request": objective, "success_criteria": [], "status": "active",
                "next_action": "formalize", "source": "user-request", "revision": 0,
                "run_id": None, "history": [{"at": _now(), "event": "created", "revision": 0}]}
        if parent_goal_id is not None:
            if not isinstance(parent_goal_id, str) or not _ID.fullmatch(parent_goal_id):
                raise ValueError("Invalid parent goal ID")
            goal["parent_goal_id"] = parent_goal_id
        save_json(path, goal)
        return goal

    def for_event(self, repo, objective, client, session, turn):
        """Deduplicate a client retry when the client supplies a stable turn ID."""
        if not session or not turn:
            return self.create(repo, objective)
        key = repr((str(Path(repo).resolve()), client, session, turn)).encode("utf-8")
        goal_id = hashlib.sha256(key).hexdigest()[:12]
        with FileLock(self._path(goal_id).with_suffix(".lock"), blocking=True):
            if self._path(goal_id).exists():
                goal = self.get(goal_id, repo)
                if not self.matches(goal, objective):
                    raise ValueError("Client turn ID was reused for a different request")
                return goal
            return self.create(repo, objective, goal_id=goal_id)

    def get(self, goal_id, repo):
        goal = read_json(self._path(goal_id))
        if not isinstance(goal, dict) or goal.get("id") != goal_id or goal.get("version") != 1:
            raise ValueError("Unknown or invalid goal")
        if goal.get("repo") != str(Path(repo).expanduser().resolve()):
            raise ValueError("Goal belongs to another project")
        return goal

    def _save_change(self, goal, event):
        goal["revision"] += 1
        goal["history"].append({"at": _now(), "event": event, "revision": goal["revision"],
                                "status": goal["status"], "next_action": goal["next_action"]})
        save_json(self._path(goal["id"]), goal)

    def bind_plan(self, goal_id, repo, plan):
        """Bind checked planner criteria to the original user objective."""
        with FileLock(self._path(goal_id).with_suffix(".lock"), blocking=True):
            goal = self.get(goal_id, repo)
            if goal["run_id"] or goal["status"] != "active":
                raise ValueError("Goal already belongs to a run or is no longer active")
            proposed = plan["goal"]
            criteria = proposed["success_criteria"]
            if (not isinstance(criteria, list) or not 1 <= len(criteria) <= 20
                    or any(not isinstance(c, str) or not c.strip() or len(c) > 1000 for c in criteria)):
                raise ValueError("Invalid goal success criteria")
            action = proposed.get("next_action")
            if not isinstance(action, str) or not action.strip() or len(action) > 1000:
                raise ValueError("Invalid goal next action")
            if any(redact(text, secrets_from_environ()) != text for text in [action, *criteria]):
                raise ValueError("Remove secrets from the goal plan")
            if goal["success_criteria"]:
                if goal["success_criteria"] != criteria or goal["next_action"] != proposed["next_action"]:
                    raise ValueError("Goal is already bound to a different plan")
                return {**plan, "goal": {key: goal[key] for key in
                        ("id", "objective", "success_criteria", "status", "next_action", "source")}}
            goal["success_criteria"] = list(criteria)
            goal["next_action"] = proposed["next_action"]
            self._save_change(goal, "plan_bound")
            snapshot = {key: goal[key] for key in
                        ("id", "objective", "success_criteria", "status", "next_action", "source")}
            return {**plan, "goal": snapshot}

    def fork_revision(self, parent_snapshot, plan, repo=None):
        """Give a reviewed revision its own goal while retaining the parent lineage."""
        goal_id = parent_snapshot.get("id")
        if repo is None:
            saved = read_json(self._path(goal_id))
            if not isinstance(saved, dict) or not isinstance(saved.get("repo"), str):
                raise ValueError("Unknown or invalid goal")
            repo = saved["repo"]
        parent = self.get(goal_id, repo)
        if any(parent_snapshot.get(key) != parent[key]
               for key in ("objective", "success_criteria", "source")):
            raise ValueError("Parent goal does not match the saved goal")
        proposed = plan["goal"]
        if any(proposed.get(key) != parent[key] for key in ("id", "objective", "source")):
            raise ValueError("A revision cannot replace the user goal")
        child = self.create(repo, parent.get("request", parent["objective"]), parent_goal_id=goal_id)
        return self.bind_plan(child["id"], repo, plan)

    def record_run(self, repo, snapshot, run_id):
        """Mirror controller transitions, rejecting a different run or changed objective."""
        goal_id = snapshot["id"]
        if (snapshot.get("status") not in _STATUSES or not isinstance(snapshot.get("next_action"), str)
                or not snapshot["next_action"].strip() or not isinstance(run_id, str) or not run_id):
            raise ValueError("Invalid goal transition")
        with FileLock(self._path(goal_id).with_suffix(".lock"), blocking=True):
            goal = self.get(goal_id, repo)
            if snapshot.get("objective") != goal["objective"]:
                raise ValueError("Goal does not match this run: objective changed")
            if snapshot.get("success_criteria") != goal["success_criteria"]:
                raise ValueError("Goal does not match this run: success criteria changed")
            if goal["run_id"] not in (None, run_id):
                raise ValueError("Goal does not match this run: resume the original run or prepare a new revision")
            if goal["status"] == "completed" and snapshot["status"] != "completed":
                raise ValueError("Completed goal cannot be reopened")
            if (goal["run_id"], goal["status"], goal["next_action"]) == (
                    run_id, snapshot["status"], snapshot["next_action"]):
                return
            goal.update(run_id=run_id, status=snapshot["status"], next_action=snapshot["next_action"])
            self._save_change(goal, "run_update")

    def report(self, goal_id, repo, status, criteria, evidence):
        """Record a client-reported result for work without a controller run."""
        if status not in _STATUSES or not isinstance(evidence, str) or not evidence.strip() or len(evidence) > 2000:
            raise ValueError("A valid status and bounded evidence are required")
        if (not isinstance(criteria, list) or not 1 <= len(criteria) <= 20
                or any(not isinstance(c, str) or not c.strip() or len(c) > 1000 for c in criteria)):
            raise ValueError("Provide 1..20 bounded success criteria")
        if any(redact(text, secrets_from_environ()) != text for text in [evidence, *criteria]):
            raise ValueError("Remove secrets from the goal report")
        with FileLock(self._path(goal_id).with_suffix(".lock"), blocking=True):
            goal = self.get(goal_id, repo)
            if (goal["run_id"] or goal["status"] not in ("active", "paused")
                    or (goal["success_criteria"] and goal.get("verification") != "client-reported")):
                raise ValueError("Only an unbound goal can be reported by a client")
            goal.update(status=status, success_criteria=criteria, next_action="none" if status == "completed"
                        else "review-client-report", client_evidence=evidence, verification="client-reported")
            self._save_change(goal, "client_reported")
            return goal

    def finish_handoff(self, goal_id, repo):
        """Leave a CLI handoff awaiting evidence, regardless of process exit code."""
        with FileLock(self._path(goal_id).with_suffix(".lock"), blocking=True):
            goal = self.get(goal_id, repo)
            if goal["run_id"] or goal["status"] != "active" or goal["success_criteria"]:
                return goal
            goal.update(status="paused", next_action="review-client-result")
            self._save_change(goal, "client_handoff_finished")
            return goal
