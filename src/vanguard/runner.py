"""Task DAG -> isolated workers -> serialized, checked Git integration."""

import hashlib
import json
import threading
import time
import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

from .contracts import overlap, owns, validate
from .coordination import CoordinationConflict, FileLock, ProjectCoordinator
from .control_plane import (ControlPlaneLog, POLICY_VERSION, RunEnvelopes, digest,
                            make_run_envelope, validate_run_envelope)
from .dispatch_evidence import DispatchJournal, DispatchStopped, TaskDispatch
from .evaluation import Evaluation, RevisionChanged, git_bytes, revision
from .learning import project_learning_dir, refresh_project_learning
from .learning_episodes import EVIDENCE_CLASSES, EpisodeStore, attempt_facts, observed_usage
from .memory import Memory
from .process import git, git_snapshot, run
from .storage import save_json
from .sessions import WorkPaused, checkpoint_path


RunLock = FileLock


def changed_paths(directory, base="HEAD"):
    tracked = git_bytes(directory, "diff", "--name-only", "--no-renames", "-z", base)
    untracked = git_bytes(directory, "ls-files", "--others", "--exclude-standard", "-z")
    return sorted({p.decode("utf-8", errors="surrogateescape") for p in (tracked + untracked).split(b"\0") if p})


def assert_scope(directory, paths, base="HEAD"):
    staged = git_bytes(directory, "diff", "--cached", "--name-only", "--no-renames", "-z", base)
    staged_paths = staged.decode("utf-8", errors="surrogateescape").split("\0")
    unexpected = sorted(p for p in set(changed_paths(directory, base) + staged_paths)
                        if p and not owns(p, paths))
    if unexpected:
        raise ValueError(f"Write scope violation: {unexpected}")


def commit(directory, message):
    return git(directory, "-c", "user.name=Vanguard", "-c", "user.email=vanguard@localhost",
               "-c", "core.hooksPath=", "commit", "-m", message)


class Orchestrator:
    def __init__(self, repo, plan, run_dir, worker, max_workers=1, timeout=120,
                 resume=False, retry_failed=False, skills_root=None, runtime=None, on_event=None,
                 coordination_wait_seconds=0, coordination_poll_seconds=2,
                 coordination_lease_seconds=300, worker_routes=None, memory_settings=None, memory_path=None,
                 evidence_class="unknown"):
        self.repo = Path(repo).resolve()
        self.plan = validate(plan)
        self.root = Path(run_dir).resolve()
        self.worker = worker
        if type(max_workers) is not int or not 1 <= max_workers <= 8:
            raise ValueError("max_workers must be 1..8 (start at 1 for a local model)")
        self.max_workers, self.timeout = max_workers, timeout
        self.resume, self.retry_failed = resume, retry_failed
        self.skills_root = skills_root
        self.runtime, self.on_event = runtime, on_event
        if evidence_class not in EVIDENCE_CLASSES:
            raise ValueError("Invalid episode evidence class")
        self.evidence_class = evidence_class
        self.episodes = EpisodeStore(self.root.parent.parent / "learning", self.repo)
        self.attempt_observations = {}
        self.recovered_episodes = {}
        self.worker_routes = worker_routes or {}
        self.memory_settings = memory_settings
        self.memory_path = memory_path if memory_path is not None else self.root.parent.parent / "memory.sqlite3"
        self.envelopes = RunEnvelopes(self.root, self.plan, self.worker_routes, timeout)
        if coordination_wait_seconds is not None and (type(coordination_wait_seconds) is not int
                                                       or coordination_wait_seconds < 0):
            raise ValueError("coordination_wait_seconds must be a non-negative integer or null")
        if type(coordination_poll_seconds) is not int or coordination_poll_seconds < 1:
            raise ValueError("coordination_poll_seconds must be a positive integer")
        if type(coordination_lease_seconds) is not int or coordination_lease_seconds < 5:
            raise ValueError("coordination_lease_seconds must be an integer >= 5")
        self.coordination_wait_seconds = coordination_wait_seconds
        self.coordination = ProjectCoordinator(
            self.root.parent.parent, self.repo,
            lease_seconds=coordination_lease_seconds, poll_seconds=coordination_poll_seconds,
        )
        self.coordination_lease = None
        self.event_lock = threading.Lock()
        self.cancel = threading.Event()
        self.fingerprint = hashlib.sha256(json.dumps(self.plan, sort_keys=True).encode()).hexdigest()

    def event(self, name, **fields):
        value = {"at": datetime.now(timezone.utc).isoformat(), "event": name, **fields}
        with self.event_lock:
            with (self.root / "events.jsonl").open("a", encoding="utf-8") as out:
                out.write(json.dumps(value, ensure_ascii=False) + "\n")
        if self.on_event:
            self.on_event(name, fields)

    def persist(self):
        save_json(self.root / "state.json", self.state)

    def write_goal(self):
        goal = self.state["goal"]
        (self.root / "GOAL.md").write_text(
            "# Goal\n\n"
            f"Objective: {goal['objective']}\n\n"
            "Success criteria:\n"
            + "".join(f"- {criterion}\n" for criterion in goal["success_criteria"])
            + f"\nStatus: {goal['status']}\nNext action: {goal['next_action']}\n"
            + f"Revision: {goal['revision']}\n",
            encoding="utf-8")

    def transition_goal(self, status, next_action, event):
        goal = self.state["goal"]
        if goal["status"] == status and goal["next_action"] == next_action:
            return
        goal["status"] = status
        goal["next_action"] = next_action
        goal["revision"] = int(goal.get("revision", 0)) + 1
        goal.setdefault("history", []).append({
            "at": datetime.now(timezone.utc).isoformat(),
            "event": event,
            "status": status,
            "next_action": next_action,
            "revision": goal["revision"],
        })
        self.write_goal()
        self.persist()
        self.event("goal_updated", event=event, status=status, next_action=next_action,
                   revision=goal["revision"])

    def next_goal_action(self):
        for task in self.plan["tasks"]:
            status = self.state["tasks"][task["id"]]["status"]
            if status == "pending":
                return task["id"]
            if status == "paused":
                return f"resume:{task['id']}"
            if status == "failed":
                return f"inspect:{task['id']}"
        return "verify-integration"

    def normalize_saved_goal(self):
        goal = self.state.get("goal")
        if not isinstance(goal, dict):
            goal = dict(self.plan["goal"])
            goal["status"] = "active"
            goal["revision"] = 0
            goal["history"] = []
            self.state["goal"] = goal
        goal.setdefault("revision", 0)
        goal.setdefault("history", [])
        self.write_goal()

    def _plan_paths(self):
        return sorted({path for task in self.plan["tasks"] for path in task["paths"]})

    def _write_coordination_status(self, status, run_id, paths, *, conflicts=(), waited_seconds=0):
        save_json(self.root / "coordination.json", {
            "version": 1,
            "status": status,
            "run_id": run_id,
            "repo": str(self.repo),
            "paths": paths,
            "conflicts": [
                {key: claim[key] for key in ("run_id", "run_dir", "paths", "pid", "heartbeat_at", "lease_until")}
                for claim in conflicts
            ],
            "waited_seconds": round(waited_seconds, 3),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        })

    def _acquire_coordination(self, run_id):
        paths = self._plan_paths()
        self._write_coordination_status("waiting", run_id, paths)

        def waiting(conflicts, waited):
            self._write_coordination_status("waiting", run_id, paths,
                                            conflicts=conflicts, waited_seconds=waited)

        try:
            lease = self.coordination.acquire(
                run_id, self.root, paths,
                wait_seconds=self.coordination_wait_seconds, on_wait=waiting,
            )
        except CoordinationConflict as error:
            self._write_coordination_status("blocked", run_id, paths,
                                            conflicts=error.conflicts, waited_seconds=error.waited_seconds)
            raise
        except BaseException:
            self._write_coordination_status("aborted", run_id, paths)
            raise
        self.coordination_lease = lease
        lease.start_heartbeat()
        self._write_coordination_status("active", run_id, paths)

    def _release_coordination(self, status="released"):
        lease = self.coordination_lease
        if lease is None:
            return
        try:
            lease.release()
        finally:
            self._write_coordination_status(status, lease.run_id, lease.record["paths"])
            self.coordination_lease = None

    def _control_plane_envelope(self, run_id, base):
        review = self.plan.get("risk_review") or {}
        route = (self.runtime or {}).get("selected", {}) if isinstance(self.runtime, dict) else {}
        allowed_paths = sorted({path for task in self.plan["tasks"] for path in task["paths"]})
        spec_hash = hashlib.sha256(self.plan["spec"].encode("utf-8")).hexdigest()
        return make_run_envelope(
            run_id=run_id,
            task_id="run",
            goal_ref=f"goal:{run_id}",
            spec_hash=spec_hash,
            risk_class=review.get("risk", "unassessed"),
            data_class="unknown",
            allowed_tools=["controller.git", "worker"],
            allowed_paths=allowed_paths,
            provider=route.get("provider") or route.get("backend") or "unknown",
            model=route.get("model") or "unknown",
            model_version=route.get("version") or "unknown",
            policy_version=POLICY_VERSION,
            time_seconds=self.timeout,
            retry_limit=None,
            cost_limit_microunits=None,
            cost_status="unknown",
            rollback_target=base,
            created_at=datetime.now(timezone.utc).isoformat(),
        )

    def _ensure_control_plane(self, run_id, base):
        envelope_path = self.root / "run-envelope.json"
        log = ControlPlaneLog(self.root / "control-plane.jsonl")
        records = log.records()
        logged = next((record for record in records
                       if record["record_type"] == "run_envelope" and record["run_id"] == run_id), None)
        if envelope_path.exists():
            envelope = validate_run_envelope(json.loads(envelope_path.read_text(encoding="utf-8")))
            if envelope["run_id"] != run_id or envelope["rollback_target"] != base:
                raise ValueError("Saved control-plane envelope does not match the run")
        else:
            envelope = logged or self._control_plane_envelope(run_id, base)
            save_json(envelope_path, envelope)
        expected = self._control_plane_envelope(run_id, base)
        immutable = ("run_id", "task_id", "goal_ref", "spec_hash", "risk_class", "data_class",
                     "allowed_tools", "allowed_paths", "policy_version", "rollback_target")
        if any(envelope[field] != expected[field] for field in immutable):
            raise ValueError("Saved control-plane envelope does not match the current plan")
        if logged is not None and logged != envelope:
            raise ValueError("Saved control-plane envelope disagrees with its journal")
        if logged is None:
            log.append_envelope(envelope)
        self.state["control_plane"] = {
            "version": 1,
            "envelope": "run-envelope.json",
            "log": "control-plane.jsonl",
        }
        self.persist()

    def initialize(self):
        # Never commit, reset or stash the user's original working tree.
        if git(self.repo, "rev-parse", "--show-toplevel").replace("\\", "/").casefold() != str(self.repo).replace("\\", "/").casefold():
            raise ValueError("--repo must name the repository root")
        if git(self.repo, "status", "--porcelain"):
            raise ValueError("Target repository must be clean; preserve and commit user work first")
        state_file = self.root / "state.json"
        if state_file.exists():
            if not self.resume:
                raise ValueError("Run exists; use resume")
            self.state = json.loads(state_file.read_text(encoding="utf-8"))
            if self.state["plan_hash"] != self.fingerprint or self.state["repo"] != str(self.repo):
                raise ValueError("Resume requires the original repository and unchanged plan")
            self.envelopes.initialize(self.state, resume=True)
            integration = Path(self.state["integration_path"])
            if git(integration, "status", "--porcelain"):
                raise ValueError("Integration worktree has uncommitted changes; inspect it before resuming")
            if git(integration, "rev-parse", "HEAD") != self.state["integration_head"]:
                raise ValueError("Integration HEAD changed outside the runner; inspect state before resuming")
            for tid, t in self.state["tasks"].items():
                saved = checkpoint_path(self.root, tid, t.get("attempt", 0))
                if t["status"] == "running" and "_learning_attempt" in t:
                    t["_learning_attempt"]["checks"] = {"passed": None, "failed": None}
                if t["status"] in ("running", "paused") and saved.exists() and not self.retry_failed:
                    t.update(status="pending", continue_worktree=True)
                    t.pop("error", None)
                    continue
                if t["status"] == "running":
                    t.update(status="failed", error="Interrupted; inspect saved worktree then resume --retry-failed")
                    self.recovered_episodes[tid] = "unknown"
                if self.retry_failed and t["status"] == "paused":
                    self.recovered_episodes[tid] = "unknown"
                if self.retry_failed and t["status"] in ("failed", "blocked", "paused"):
                    t.update(status="pending")
                    t.pop("continue_worktree", None)
                    t.pop("error", None)
            self.normalize_saved_goal()
            self.persist()
            self._acquire_coordination(self.state["run_id"])
            self._ensure_control_plane(self.state["run_id"], self.state["base"])
            return
        if self.resume:
            raise ValueError("No saved run to resume")
        run_id = uuid.uuid4().hex[:12]
        planned_base = git(self.repo, "rev-parse", "HEAD")
        expected_base = (self.runtime or {}).get("base_head") if isinstance(self.runtime, dict) else None
        if expected_base and planned_base != expected_base:
            raise ValueError("Project HEAD changed after planning; prepare a fresh task")
        self._acquire_coordination(run_id)
        base = git(self.repo, "rev-parse", "HEAD")
        if base != planned_base or (expected_base and base != expected_base) \
                or git(self.repo, "status", "--porcelain"):
            raise ValueError("Project changed while waiting for coordination; prepare a fresh task")
        branch = f"vanguard/{run_id}/integration"
        integration = self.root / "integration"
        git(self.repo, "worktree", "add", "-b", branch, str(integration), base)
        goal = dict(self.plan["goal"])
        goal.update(status="active", revision=0, history=[{
            "at": datetime.now(timezone.utc).isoformat(), "event": "run_started",
            "status": "active", "next_action": goal["next_action"], "revision": 0,
        }])
        self.state = {"run_id": run_id, "repo": str(self.repo), "base": base,
                      "plan_hash": self.fingerprint, "integration_branch": branch,
                      "integration_path": str(integration), "integration_head": base,
                      "status": "running", "goal": goal,
                      "control_plane": {"version": 1, "envelope": "run-envelope.json",
                                        "log": "control-plane.jsonl"},
                      "tasks": {t["id"]: {"status": "pending", "attempt": 0}
                                for t in self.plan["tasks"]}}
        self.envelopes.initialize(self.state, resume=False)
        save_json(self.root / "plan.json", self.plan)
        (self.root / "SPEC.md").write_text(self.plan["spec"] + "\n", encoding="utf-8")
        self.write_goal()
        self.persist()
        self._ensure_control_plane(run_id, base)

    def prepare(self, task):
        record = self.state["tasks"][task["id"]]
        envelope = self.envelopes.tasks.get(task["id"])
        if envelope is not None:
            record["envelope_sha256"] = digest(envelope)
        if record.pop("continue_worktree", False):
            directory = Path(record["path"])
            if not directory.resolve().is_relative_to(self.root / "workers"):
                raise ValueError("Saved worker path is outside this run")
            if git(directory, "branch", "--show-current") != record["branch"]:
                raise ValueError("Worker branch changed outside the runner")
            self.start_evaluation(task, record, resumed=True)
            self.observe_scope(task, directory, record["base_head"], "resume")
            record.update(status="running", continued=True)
            self.transition_goal("active", task["id"], "task_continued")
            self.persist()
            self.event("task_continued", task=task["id"], attempt=record["attempt"])
            return directory
        attempt = record.get("attempt", 0) + 1
        if envelope is not None:
            limit = envelope["budgets"]["max_retries"]
            if limit is not None and attempt - 1 > limit:
                raise ValueError("Control plane envelope retry budget exhausted")
        directory = self.root / "workers" / f"{task['id']}-{attempt}"
        branch = f"vanguard/{self.state['run_id']}/{task['id']}-{attempt}"
        git(self.repo, "worktree", "add", "-b", branch, str(directory), self.state["integration_head"])
        record.update(status="running", attempt=attempt, path=str(directory), branch=branch,
                      base_head=self.state["integration_head"], continued=False)
        self.start_evaluation(task, record)
        self.transition_goal("active", task["id"], "task_started")
        self.persist()
        self.event("task_started", task=task["id"], attempt=attempt)
        return directory

    def attempt_key(self, task_id):
        return task_id, self.state["tasks"][task_id]["attempt"]

    def start_evaluation(self, task, record, *, resumed=False):
        runtime = self.runtime or {}
        role = task.get("role", "implementer")
        selection = self.worker_routes.get(role) or runtime.get("routes", {}).get(role) or runtime.get("selected", {})
        key = self.attempt_key(task["id"])
        self.evaluation.start(key, selection, record["base_head"], resumed=resumed)
        descriptor = attempt_facts(task, selection, self.evidence_class)
        if (descriptor["evidence_class"] == "unknown" and self.runtime
                and selection.get("backend") in {"codex", "hermes", "local"}):
            descriptor["evidence_class"] = "live-route"
        prior = record.get("_learning_attempt") if resumed else None
        recoveries = None if resumed else 0
        if prior is not None:
            recoveries = prior["recoveries"]
            if recoveries is not None:
                recoveries += 1
            for field in ("route_sha256", "strategy_sha256", "evidence_class"):
                if descriptor[field] != prior["descriptor"][field]:
                    descriptor[field] = "unknown" if field == "evidence_class" else None
        checks = dict(prior["checks"]) if prior else dict.fromkeys(("passed", "failed"), None if resumed else 0)
        record["_learning_attempt"] = {"descriptor": descriptor, "recoveries": recoveries, "checks": checks}
        self.attempt_observations[key] = (None if resumed else time.monotonic(), checks.copy())

    def queue_episode(self, task_id, outcome):
        record = self.state["tasks"][task_id]
        saved = record.pop("_learning_attempt", None)
        if saved is None:
            return  # A pre-episode run may have been interrupted before this upgrade.
        key = self.attempt_key(task_id)
        started, checks = self.attempt_observations.pop(key, (None, saved["checks"]))
        run_path = self.root.relative_to(self.repo).parts if self.root.is_relative_to(self.repo) else ()
        ref = None
        if (len(run_path) == 3 and run_path[:2] == (".vanguard", "runs")
                and len(run_path[2]) == 12 and all(c in "0123456789abcdef" for c in run_path[2])):
            ref = f".vanguard/runs/{run_path[2]}/evaluation/{task_id}/{key[1]}.json"
        tokens, cost = observed_usage(getattr(self, "dispatch_journal", None), key)
        evidence_class = saved["descriptor"]["evidence_class"]
        if evidence_class == "live-route" and not self.worker_invoked(key):
            evidence_class = "unknown"
        self.state.setdefault("_pending_episodes", {})[task_id] = {
            **saved["descriptor"], "run_id": self.state["run_id"], "task_id": task_id, "attempt": key[1],
            "verification": "verified" if outcome == "accepted" else "unverified",
            "outcome": outcome, "evidence_class": evidence_class, "checks": checks,
            "evidence_ref": ref, "served_model_version_sha256": None,
            "metrics": {"retry_count": key[1] - 1, "recovery_count": saved["recoveries"],
                        "context_switch_count": self.observed_context_switches(task_id),
                        "duration_seconds": round(time.monotonic() - started, 3) if started is not None else None,
                        "total_tokens": tokens, "cost_usd": cost},
        }

    def worker_invoked(self, key):
        _, manifest = self.evaluation.read(*key)
        return any(event.get("kind") == "worker" and event.get("source") == "worker"
                   and event.get("operation") == "invoke"
                   and event.get("status") == "completed"
                   for event in manifest["events"])

    def observed_context_switches(self, task_id):
        path = self.root / "events.jsonl"
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return None
        count = 0
        for line in lines:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                return None
            if not isinstance(event, dict):
                return None
            if event.get("event") == "context_rollover" and event.get("task") == task_id:
                count += 1
        return count

    def flush_episodes(self):
        # The terminal state and its pending episode are saved together. A lost
        # acknowledgement can replay the identical payload on the next resume.
        pending = self.state.get("_pending_episodes")
        if pending:
            for facts in pending.values():
                self.episodes.record(facts)
            self.state.pop("_pending_episodes")
            self.persist()

    def observe_scope(self, task, directory, base, phase):
        return self.evaluation.observe(
            self.attempt_key(task["id"]), phase, "literal_scope", directory,
            lambda: assert_scope(directory, task["paths"], base), base=base, stable=True,
        )

    def observe_check(self, key, phase, index, argv, directory, *, links=None, expected=None):
        try:
            result = self.evaluation.observe(
                key, phase, index, directory, lambda: run(argv, directory, self.timeout),
                argv=argv, stable=phase != "red", links=links, expected=expected,
            )
        except RevisionChanged:
            self.count_episode_check(key, "failed")
            raise
        passed = result["code"] == 0 and not result["timeout"]
        self.count_episode_check(key, "passed" if passed else "failed")
        return result

    def count_episode_check(self, key, outcome):
        observation = self.attempt_observations.get(key)
        if observation is not None and observation[1][outcome] is not None:
            observation[1][outcome] += 1

    def perform(self, task, directory):
        record = self.state["tasks"][task["id"]]
        envelope = self.envelopes.tasks.get(task["id"])
        if envelope is not None:
            for path in envelope["allowed_paths"]:
                if not (directory / path).resolve().is_relative_to(directory.resolve()):
                    raise ValueError("Control plane envelope path resolves outside the worker worktree")
        base = record.get("base_head") or git(directory, "rev-parse", "HEAD")
        evidence = {"base": base, "git_before": git_snapshot(directory)}
        red_file = self.root / "evidence" / f"red-{task['id']}-{record['attempt']}.json"
        if record.get("continued") and red_file.exists():
            evidence["red"] = json.loads(red_file.read_text(encoding="utf-8"))
        elif "red" in task:
            index = task["red"]["check"]
            red = self.observe_check(self.attempt_key(task["id"]), "red", index,
                                     task["checks"][index], directory)
            evidence["red"] = red
            save_json(red_file, red)
            reproduced = red["code"] != 0 and not red["timeout"] and task["red"]["contains"] in red["output"]
            self.evaluation.append(self.attempt_key(task["id"]), kind="gate", source="controller",
                                   phase="red", status="passed" if reproduced else "failed")
            if not reproduced:
                raise ValueError("RED gate did not reproduce the expected failing behavior")
        goal_context = {key: self.state["goal"][key]
                        for key in ("objective", "success_criteria", "status", "next_action", "source")}
        recall = self.memory.recall(str(self.repo), query=task["title"], limit=3)
        if recall["status"] == "degraded":
            self.event("memory_degraded", task=task["id"], source=recall["source"])
        context = {"spec": self.plan["spec"], "goal": goal_context, "run_dir": str(self.root),
                   "project_root": str(self.repo),
                   "attempt": self.state["tasks"][task["id"]]["attempt"],
                   "cancel": self.cancel,
                   "report": lambda event, **fields: self.event(event, task=task["id"], **fields),
                   "skills_root": str(self.skills_root) if self.skills_root else None,
                   "timeout": self.timeout,
                   "memory": recall["facts"]}
        worker_task = deepcopy(task)
        if envelope is not None:
            context["envelope"] = deepcopy(envelope)
            dispatch = TaskDispatch(self.dispatch_journal, envelope, record["envelope_sha256"],
                                    record["attempt"],
                                    (self.plan.get("risk_review") or {}).get("human_gate_required"))
            context["dispatch_policy"] = dispatch
            def invoke_worker():
                return dispatch.invoke("worker", lambda: self.worker(worker_task, directory, context),
                                       billable=envelope["backend"] != "local")
        else:
            def invoke_worker():
                return self.worker(worker_task, directory, context)
        result = self.evaluation.observe(self.attempt_key(task["id"]), "worker", "invoke", directory,
                                         invoke_worker, source="worker")
        evidence["worker"] = result
        evidence["git_after_worker"] = git_snapshot(directory)
        self.observe_scope(task, directory, base, "post_worker")
        if changed_paths(directory):
            git(directory, "add", "-A")
        self.observe_scope(task, directory, base, "candidate")
        git(directory, "diff", "--cached", "--check")
        candidate = revision(directory)
        tree = git(directory, "write-tree")
        checks = [self.observe_check(self.attempt_key(task["id"]), "acceptance", index, argv, directory,
                                     expected=candidate)
                  for index, argv in enumerate(task["checks"])]
        evidence["checks"] = checks
        evidence["git_after_checks"] = git_snapshot(directory)
        save_json(self.root / "evidence" / f"{task['id']}-{self.state['tasks'][task['id']]['attempt']}.json", evidence)
        if any(c["code"] != 0 for c in checks):
            raise ValueError("Task acceptance check failed; inspect evidence")
        self.observe_scope(task, directory, base, "pre_commit")
        if revision(directory) != candidate or git(directory, "write-tree") != tree:
            raise ValueError("Checked revision differs from the commit candidate")
        if git(directory, "diff", "--name-only") or git(directory, "ls-files", "--others", "--exclude-standard"):
            raise ValueError("Checked files differ from the staged candidate")
        if git(directory, "diff", "--cached", "--name-only"):
            commit(directory, f"feat: {task['title']}")
        if git(directory, "rev-parse", "HEAD^{tree}") != tree:
            raise ValueError("Committed tree differs from the checked candidate")
        evidence["commit"] = git(directory, "rev-parse", "HEAD")
        evidence["git_after_commit"] = git_snapshot(directory)
        self.evaluation.append(self.attempt_key(task["id"]), kind="candidate", source="controller",
                               phase="commit", status="completed", revision=candidate,
                               commit=evidence["commit"], tree=tree)
        save_json(self.root / "evidence" / f"{task['id']}-{self.state['tasks'][task['id']]['attempt']}.json", evidence)
        return evidence

    def integrate(self, task, evidence):
        directory = Path(self.state["integration_path"])
        tip = self.state["integration_head"]
        merge_evidence = {"task_commit": evidence["commit"], "git_before": git_snapshot(directory)}
        try:
            git(directory, "-c", "core.hooksPath=", "merge", "--no-ff", "--no-commit", evidence["commit"])
            staged_tree = git(directory, "write-tree")
            candidate = revision(directory)
            # Recheck earlier tasks too: a worker may have started from an older tip.
            selected = [t for t in self.plan["tasks"] if t["id"] == task["id"]
                        or self.state["tasks"][t["id"]]["status"] == "merged"]
            checks = [{"task": t["id"], **self.observe_check(
                self.attempt_key(t["id"]), "integration", index, argv, directory,
                links=[self.attempt_key(task["id"])], expected=candidate,
            )} for t in selected for index, argv in enumerate(t["checks"])]
            merge_evidence["checks"] = checks
            if any(c["code"] for c in checks):
                raise ValueError("Merged task regressed acceptance checks")
            if git(directory, "write-tree") != staged_tree:
                raise ValueError("Acceptance checks changed staged merge content")
            if revision(directory) != candidate:
                raise ValueError("Checked revision differs from the merge candidate")
            git(directory, "diff", "--check")
            # merge --no-commit leaves the intended changes staged. Checks must not edit them.
            if git(directory, "diff", "--name-only") or git(directory, "ls-files", "--others", "--exclude-standard"):
                raise ValueError("Acceptance checks modified the integration worktree")
            merge = run(["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"], directory)
            if merge["code"] == 0:
                commit(directory, f"merge: {task['title']}")
            merge_evidence["commit"] = git(directory, "rev-parse", "HEAD")
            merge_evidence["git_after"] = git_snapshot(directory)
            save_json(self.root / "evidence" / f"merge-{task['id']}.json", merge_evidence)
        except BaseException:
            self.abort_merge(directory, tip)
            raise
        self.state["integration_head"] = git(directory, "rev-parse", "HEAD")
        record = self.state["tasks"][task["id"]]
        record.update(evidence, status="merged")
        self.queue_episode(task["id"], "accepted")
        self.transition_goal("active", self.next_goal_action(), "task_merged")
        self.persist()
        self.event("task_merged", task=task["id"], commit=record["commit"])
        self.memory.put(f"{self.state['run_id']}:{task['id']}", str(self.repo),
                        f"{task['title']}: merged {record['commit']}; acceptance checks passed",
                        str(self.root / "evidence" / f"merge-{task['id']}.json"))

    def abort_merge(self, directory, tip):
        # Only our own dedicated integration worktree, never the user's worktree.
        if Path(directory).resolve() != (self.root / "integration").resolve():
            raise RuntimeError("Refusing rollback outside the dedicated integration worktree")
        result = run(["git", "merge", "--abort"], directory)
        if result["code"]:
            if git(directory, "status", "--porcelain"):
                raise RuntimeError(f"Integration needs inspection at {directory}; merge abort failed: {result['output']}")
        if git(directory, "rev-parse", "HEAD") != tip:
            raise RuntimeError("Unexpected HEAD after merge abort")

    def execute(self):
        self.root.mkdir(parents=True, exist_ok=True)
        with RunLock(self.root / "run.lock"):
            try:
                self.initialize()
                self.evaluation = Evaluation(self.root, self.state["run_id"])
                if self.runtime is not None:
                    runtime = self.runtime
                    if self.envelopes.tasks:
                        runtime = {**runtime, "routes": self.worker_routes, "envelope_routes_version": 1}
                    save_json(self.root / "runtime.json", runtime)
                self.dispatch_journal = None
                if self.envelopes.tasks or self.state.get("dispatch_journal_version") == 1:
                    self.dispatch_journal = DispatchJournal(self.root, self.state)
                    if self.envelopes.tasks:
                        self.state["dispatch_journal_version"] = 1
                self.flush_episodes()
                for task_id, outcome in self.recovered_episodes.items():
                    self.queue_episode(task_id, outcome)
                self.flush_episodes()
                self.memory = Memory(self.memory_path, self.memory_settings)
                self.state["status"] = "running"
                if self.resume:
                    self.transition_goal("active", self.next_goal_action(), "run_resumed")
                self.persist()
                active = {}
                try:
                    with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
                        while True:
                            merged = {k for k, v in self.state["tasks"].items() if v["status"] == "merged"}
                            failed = {k for k, v in self.state["tasks"].items()
                                      if v["status"] in ("failed", "blocked")}
                            for task in self.plan["tasks"]:
                                record = self.state["tasks"][task["id"]]
                                if record["status"] != "pending":
                                    continue
                                deps = set(task.get("depends_on", []))
                                if deps & failed:
                                    record.update(status="blocked", error="Dependency failed")
                                    continue
                                if len(active) >= self.max_workers or not deps <= merged:
                                    continue
                                if any(overlap(task["paths"], other["paths"]) for other in active.values()):
                                    continue
                                if task["id"] in self.envelopes.tasks:
                                    task = {**task, "paths": list(self.envelopes.tasks[task["id"]]["allowed_paths"])}
                                directory = self.prepare(task)
                                active[pool.submit(self.perform, task, directory)] = task
                            self.persist()
                            if not active:
                                # Plans need not be stored in topological order. Propagate all failures.
                                while True:
                                    failed = {k for k, v in self.state["tasks"].items()
                                              if v["status"] in ("failed", "blocked")}
                                    blocked = [t for t in self.plan["tasks"]
                                               if self.state["tasks"][t["id"]]["status"] == "pending"
                                               and set(t.get("depends_on", [])) & failed]
                                    if not blocked:
                                        break
                                    for t in blocked:
                                        self.state["tasks"][t["id"]].update(status="blocked", error="Dependency failed")
                                break
                            try:
                                complete, _ = wait(active, return_when=FIRST_COMPLETED)
                            except KeyboardInterrupt:
                                self.cancel.set()
                                raise
                            for future in complete:
                                task = active.pop(future)
                                try:
                                    self.integrate(task, future.result())
                                except WorkPaused as error:
                                    record = self.state["tasks"][task["id"]]
                                    _, checks = self.attempt_observations.pop(self.attempt_key(task["id"]))
                                    record["_learning_attempt"]["checks"] = checks
                                    record.update(status="paused", error=str(error))
                                    self.transition_goal("paused", f"resume:{task['id']}", "task_paused")
                                    self.event("task_paused", task=task["id"], reason=str(error))
                                    self.persist()
                                except Exception as error:
                                    record = self.state["tasks"][task["id"]]
                                    if record["status"] == "merged":
                                        raise
                                    record.update(status="failed", error=str(error))
                                    self.queue_episode(task["id"], "unknown" if isinstance(error, DispatchStopped)
                                                       else "rejected")
                                    self.transition_goal("active", f"inspect:{task['id']}", "task_failed")
                                    self.event("task_failed", task=task["id"], error=str(error))
                                    self.persist()
                                self.flush_episodes()
                    if all(t["status"] == "merged" for t in self.state["tasks"].values()):
                        links = [self.attempt_key(t["id"]) for t in self.plan["tasks"]]
                        checks = []
                        clean = False
                        final_directory = self.state["integration_path"]
                        final_candidate = revision(final_directory)
                        try:
                            for index, argv in enumerate(self.plan["integration_checks"]):
                                checks.append(self.observe_check(
                                    (None, None), "final", index, argv, final_directory,
                                    links=links, expected=final_candidate,
                                ))
                        except RevisionChanged as error:
                            checks.append(error.result)
                        else:
                            clean = (revision(final_directory) == final_candidate
                                     and not git(final_directory, "status", "--porcelain"))
                        self.state["integration_checks"] = checks
                        self.state["status"] = "complete" if clean and all(c["code"] == 0 for c in checks) else "failed"
                        if not clean:
                            self.state["error"] = "Final checks modified the integration worktree"
                        self.transition_goal("completed" if self.state["status"] == "complete" else "failed",
                                             "review-run" if self.state["status"] == "complete" else "inspect-run",
                                             "run_finished")
                    else:
                        self.state["status"] = ("paused" if any(t["status"] == "paused"
                                                for t in self.state["tasks"].values()) else "failed")
                        self.transition_goal("paused" if self.state["status"] == "paused" else "failed",
                                             "resume-run" if self.state["status"] == "paused" else "inspect-run",
                                             "run_finished")
                except BaseException:
                    self.state["status"] = "interrupted"
                    self.transition_goal("paused", "resume-run", "run_interrupted")
                    self.persist()
                    raise
                if self.envelopes.tasks:
                    self.state["dispatch_cost"] = self.dispatch_journal.totals()
                self.persist()
                self.event("run_finished", status=self.state["status"])
                try:
                    learning_root = self.root.parent.parent / "learning"
                    refresh_project_learning(self.root.parent, learning_root, self.repo)
                    self.state["learning_report"] = str(project_learning_dir(learning_root, self.repo) / "REPORT.md")
                except Exception as error:
                    # Learning/reporting is auxiliary: preserve the accepted run result and expose the failure.
                    self.state["learning_error"] = f"{type(error).__name__}: {str(error)[:500]}"
                self.persist()
                return self.state
            finally:
                if self.coordination_lease is not None:
                    self._release_coordination("released" if hasattr(self, "state") else "aborted")
