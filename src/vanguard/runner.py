"""Task DAG -> isolated workers -> serialized, checked Git integration."""

import hashlib
import json
import os
import math
import re
import threading
import time
import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic

from .agents import (SPECIALIZED_TOOLS, CodexWorker, HermesWorker, LocalWorker,
                     continuation_kind, validate_task_route)
from .action_recovery import ActionRecoveryStore, RecoveryBlocked
from .retry_strategy import RetryStrategy
from .budget import RunBudget, validate_budget
from .run_budget import RunBudget as DeadlineBudget
from .verification_reserve import VerificationReserve, check_identity, failure_signature, observed_progress
from .capabilities import build_catalog
from .check_execution import CheckExecutionCache, check_key, verified_toolchain
from .check_runtime import check_policy, run_container_check
from .contracts import ContractError, overlap, owns, validate
from .coordination import CoordinationConflict, CoordinationError, FileLock, ProjectCoordinator
from .control_plane import (ControlPlaneLog, POLICY_VERSION, RunEnvelopes, digest,
                            make_run_envelope, validate_run_envelope)
from .dispatch_evidence import DispatchJournal, DispatchStopped, TaskDispatch
from .evaluation import Evaluation, RevisionChanged, git_bytes, revision
from .artifacts import ArtifactCollector
from .app_runtime import AppRuntime
from .outcomes import OutcomeStore
from .capabilities import capability_report
from .handoffs import HandoffStore, create as create_handoff
from .learning import project_learning_dir, refresh_project_learning
from .learning_episodes import EVIDENCE_CLASSES, EpisodeStore, attempt_facts, observed_usage
from .memory import Memory
from .process import git, git_snapshot, python_executable, run
from .run_cleanup import cleanup_completed_run
from .quality import changed_coverage, changed_lines, compare_benchmarks, git_document, load_evals, validate_quality
from .redact import redact, redact_argv, secrets_from_environ
from .storage import save_json, write_bytes
from .test_selection import select_tests
from .sessions import UncertainAction, WorkPaused, checkpoint_path
from .scorecard import build_scorecard
from .stop_reasons import (ObservedFailure, append_best_effort, classify_check,
                           classify_exception)


RunLock = FileLock
_WORKER_HEARTBEAT_INTERVAL = 5


class RunDeadlineExpired(RuntimeError):
    """The original run allowance no longer permits work to start."""


def compatible(task, active):
    resources = set(task.get("exclusive_resources", []))
    return all(not overlap(task["paths"], other["paths"])
               and resources.isdisjoint(other.get("exclusive_resources", [])) for other in active)


def changed_paths(directory, base="HEAD"):
    tracked = git_bytes(directory, "diff", "--name-only", "--no-renames", "-z", base)
    untracked = git_bytes(directory, "ls-files", "--others", "--exclude-standard", "-z")
    return sorted({p.decode("utf-8", errors="surrogateescape") for p in (tracked + untracked).split(b"\0") if p})


class IntegrationBlocked(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def assert_project_current(repo, base, paths):
    if git(repo, "rev-parse", "HEAD") != base:
        raise IntegrationBlocked("stale_base", "Project HEAD changed; prepare a new task from the new base")
    staged = git_bytes(repo, "diff", "--cached", "--name-only", "--no-renames", "-z", base)
    staged_paths = [p.decode("utf-8", errors="surrogateescape") for p in staged.split(b"\0") if p]
    changed = set(changed_paths(repo, base) + staged_paths)
    if any(owns(path, paths) for path in changed):
        raise IntegrationBlocked("external_edit", "An external edit overlaps the declared paths; inspect it first")


def assert_scope(directory, paths, base="HEAD"):
    staged = git_bytes(directory, "diff", "--cached", "--name-only", "--no-renames", "-z", base)
    staged_paths = staged.decode("utf-8", errors="surrogateescape").split("\0")
    unexpected = sorted(p for p in set(changed_paths(directory, base) + staged_paths)
                        if p and not owns(p, paths))
    if unexpected:
        raise ValueError(f"Write scope violation: {unexpected}")


def failed_check_feedback(task, checks, limit=12000):
    failed_indexes = [index for index, check in enumerate(checks) if check["code"] != 0]
    failures = []
    diagnostics = []
    for index in failed_indexes[:8]:
        check = checks[index]
        argv = task["checks"][index] if index < len(task["checks"]) else ["controller-browser"]
        failures.append({"index": index, "argv": [value[:80] for value in
                                                redact_argv(argv[:8], secrets_from_environ())],
                         "code": check["code"], "timeout": bool(check.get("timeout"))})
        output = check.get("output") or ""
        if output and len(diagnostics) < 3:
            diagnostic = {"index": index, "output": str(output)[-1200:]}
            if check.get("log_ref"):
                diagnostic["log_ref"] = check["log_ref"]
            diagnostics.append(diagnostic)
    feedback = {"failed_check_count": len(failed_indexes), "failed_check_indexes": failed_indexes[:64],
                "omitted_check_indexes": max(0, len(failed_indexes) - 64),
                "failed_checks": failures, "diagnostics": diagnostics}
    while len(json.dumps(feedback, ensure_ascii=False)) > limit and diagnostics:
        current = diagnostics[-1]["output"]
        if len(current) > 300:
            diagnostics[-1]["output"] = current[-max(300, len(current) // 2):]
        else:
            diagnostics.pop()
    return feedback


def commit(directory, message):
    return git(directory, "-c", "user.name=Vanguard", "-c", "user.email=vanguard@localhost",
               "-c", "core.hooksPath=", "commit", "-m", message)


class Orchestrator:
    def __init__(self, repo, plan, run_dir, worker, max_workers=1, timeout=300,
                 resume=False, retry_failed=False, skills_root=None, runtime=None, on_event=None,
                 coordination_wait_seconds=0, coordination_poll_seconds=2,
                 coordination_lease_seconds=300, worker_routes=None, memory_settings=None, memory_path=None,
                 web_search_enabled=False, checks_inherit_env=False, checks_redact_output=True,
                 check_settings=None, budget_settings=None, quality_settings=None,
                 evidence_class="unknown", deduplicable_integration_checks=(),
                 check_oracle_version=None, check_toolchain_fingerprint=None, goal_store=None,
                 browser_observer=None, check_reconciler=None, worker_reconciler=None, auxiliary_router=None,
                 configured_runtime=None):
        self.browser_observer = browser_observer
        self.check_reconciler = check_reconciler
        self.worker_reconciler = worker_reconciler
        self.auxiliary_router = auxiliary_router
        self.configured_runtime = configured_runtime
        self.repo = Path(repo).resolve()
        self.plan = validate(plan)
        if configured_runtime and set(configured_runtime.tasks) - {task["id"] for task in self.plan["tasks"]}:
            raise ValueError("Runtime action grants reference tasks outside this plan")
        self.root = Path(run_dir).resolve()
        self.goal_store = goal_store
        self.worker = worker
        if type(max_workers) is not int or not 1 <= max_workers <= 8:
            raise ValueError("max_workers must be 1..8 (start at 1 for a local model)")
        runtime_config = runtime if isinstance(runtime, dict) else {}
        profiles = [runtime_config.get("selected", {}), *(worker_routes or runtime_config.get("routes", {})).values()]
        limits = [profile["max_workers"] for profile in profiles if isinstance(profile, dict) and "max_workers" in profile]
        if any(type(n) is not int or not 1 <= n <= 8 for n in limits):
            raise ValueError("Profile max_workers must be 1..8")
        self.max_workers = min(max_workers, plan.get("max_workers", 8), *limits)
        self.timeout = timeout
        self.checks_inherit_env = bool(checks_inherit_env)
        self.check_settings = dict(check_settings or {})
        self.budget_settings = validate_budget(budget_settings)
        self.quality_settings = validate_quality(quality_settings)
        if (self.budget_settings.get("max_cost") or self.budget_settings.get("role_max_cost")) and not resume and os.environ.get("VANGUARD_CONTROL_PLANE") != "1":
            raise ValueError("A cost budget requires VANGUARD_CONTROL_PLANE=1")
        self.check_policy = check_policy(self.check_settings, self.checks_inherit_env)
        self.check_backend = self.check_policy["backend"]
        self.redaction_secrets = secrets_from_environ() if checks_redact_output else ()
        self.resume, self.retry_failed = resume, retry_failed
        self.skills_root = skills_root
        self.runtime, self.on_event = runtime, on_event
        if evidence_class not in EVIDENCE_CLASSES:
            raise ValueError("Invalid episode evidence class")
        self.evidence_class = evidence_class
        self.episodes = EpisodeStore(self.root.parent.parent / "learning", self.repo)
        self.attempt_observations = {}
        self.worker_routes = worker_routes or {}
        self.deduplicable_integration_checks = frozenset(deduplicable_integration_checks)
        self.plan_deduplicable_checks = {
            task["id"]: frozenset(task.get("deduplicable_checks", [])) for task in self.plan["tasks"]
        }
        self.cache_scope_paths = tuple(sorted({path for task in self.plan["tasks"] for path in task["paths"]}))
        self.check_oracle_version = (check_oracle_version if check_oracle_version is not None
                                     else self.plan.get("check_oracle_version"))
        self.check_toolchain_fingerprint = (check_toolchain_fingerprint if check_toolchain_fingerprint is not None
                                            else self.plan.get("check_toolchain_fingerprint"))
        self.check_cache = CheckExecutionCache()
        self.memory_settings = memory_settings
        self.memory_path = memory_path if memory_path is not None else self.root.parent.parent / "memory.sqlite3"
        # Preserve the public envelope's historical default when the check default changes.
        self.envelope_timeout = 120 if timeout == 300 else timeout
        self.envelopes = RunEnvelopes(self.root, self.plan, self.worker_routes, self.envelope_timeout,
                                      web_search_enabled=web_search_enabled)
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
        self.queue_wait_seconds = 0.0
        self.dispatch_journal = None
        self.event_lock = threading.Lock()
        self.cancel = threading.Event()
        self.deadline_budget = None
        self.budget = None
        self.verification_reserve = None
        self.deadline = None
        self.cancellation_grace = 5
        self.run_budget_seconds = self._budget_options()
        self.checked_criteria = {}
        self.deadline_workers_unsettled = False
        fingerprint_started = time.monotonic()
        self.fingerprint = hashlib.sha256(json.dumps(self.plan, sort_keys=True).encode()).hexdigest()
        self.fingerprint_seconds = round(time.monotonic() - fingerprint_started, 6)

    def event(self, name, **fields):
        value = {"at": datetime.now(timezone.utc).isoformat(), "event": name, **fields}
        with self.event_lock:
            with (self.root / "events.jsonl").open("a", encoding="utf-8") as out:
                out.write(json.dumps(value, ensure_ascii=False) + "\n")
        if self.on_event:
            self.on_event(name, fields)

    def stop_record(self, *, scope, task_id=None, attempt=0, status, reason,
                    next_action, error_type=None):
        return append_best_effort(
            self.root, self.state, scope=scope, task_id=task_id, attempt=attempt,
            status=status, reason=reason, next_action=next_action, error_type=error_type,
        )

    def task_stop_record(self, task, status, error, next_action):
        reason, error_type = classify_exception(error)
        record = self.state["tasks"][task["id"]]
        self.stop_record(scope="task", task_id=task["id"], attempt=record.get("attempt", 0),
                         status=status, reason=reason, next_action=next_action,
                         error_type=error_type)

    def persist(self):
        if self.deadline_budget is not None and "run_budget" in self.state:
            self.state["run_budget"].update(self.deadline_budget.snapshot())
        save_json(self.root / "state.json", self.state)

    def _budget_options(self):
        options = self.plan.get("control_plane", {})
        if not isinstance(options, dict):
            raise ValueError("Invalid control_plane options")
        for field, low, high in (("run_budget_seconds", 1, 604800), ("cancellation_grace_seconds", 0, 60)):
            value = options.get(field)
            if value is not None and (type(value) not in (int, float) or not math.isfinite(value)
                                      or not low <= value <= high):
                raise ValueError(f"{field} must be between {low} and {high}")
        grace = options.get("cancellation_grace_seconds")
        self.cancellation_grace = 5 if grace is None else grace
        return options.get("run_budget_seconds")

    def _start_budget(self, seconds):
        self.deadline_budget = DeadlineBudget.start(seconds)
        self.deadline = time.monotonic() + self.deadline_budget.remaining()

    def _resume_budget(self, seconds):
        if seconds is None:
            return
        ledger = self.state.get("run_budget", {})
        if not {"remaining_seconds", "last_wall_time", "expires_at"} <= ledger.keys():
            raise ValueError("Saved run budget ledger is incomplete")
        self.deadline_budget = DeadlineBudget.resume(ledger)
        self.deadline = time.monotonic() + self.deadline_budget.remaining()
        if ledger.get("blocker"):
            self.deadline_budget.blocker = ledger["blocker"]
        self._check_deadline()

    def _check_deadline(self):
        if self.deadline_budget is None:
            return
        if (self.deadline_budget.remaining() <= 0 or self.deadline_budget.blocker
                or time.monotonic() >= self.deadline):
            self.cancel.set()
            raise RunDeadlineExpired(self.deadline_budget.blocker or "Run deadline expired")

    def _verification_key(self, phase, argv):
        if self.check_backend != "native":
            return None
        resolved = [python_executable() if part == "{python}" else part for part in argv]
        toolchain = verified_toolchain(resolved)
        if toolchain is None:
            return None
        environment = hashlib.sha256(json.dumps(
            [sorted(os.environ.items()), self.check_policy], sort_keys=True).encode()).hexdigest()
        return check_identity([phase, *resolved], environment, toolchain["fingerprint"])

    def _remaining_verification(self):
        """Conservatively count pending acceptance, integration and final checks."""
        quality = (self.quality_settings.get("after_edit_checks", [])
                   + self.quality_settings.get("task_checks", []))
        tasks = [t for t in self.plan["tasks"]
                 if self.state["tasks"][t["id"]]["status"] in ("pending", "running", "merged")]
        merged = [t for t in tasks if self.state["tasks"][t["id"]]["status"] == "merged"]
        pending = [t for t in tasks if t not in merged]
        checks = []
        for task in pending:
            checks.extend(("acceptance", argv) for argv in task["checks"])
            checks.extend(("acceptance", item["argv"]) for item in quality)
            merged.append(task)
            for included in merged:
                checks.extend(("integration", argv) for argv in included["checks"])
            checks.extend(("integration", item["argv"]) for item in quality)
        checks.extend(("final", argv) for argv in self.plan["integration_checks"])
        checks.extend(("final", item["argv"]) for item in self.quality_settings.get("final_checks", []))
        if self.quality_settings.get("eval_manifest"):
            checks.extend(("final", item["argv"]) for item in load_evals(
                self.repo, self.quality_settings["eval_manifest"], self.state["base"]))
        # Artifact paths are generated at execution time, so use the configured limit.
        checks.extend(("final", None) for _ in self.quality_settings.get("benchmarks", []))
        if self.quality_settings.get("coverage"):
            checks.append(("final", None))
        browser_checks = sum(1 for task in pending if "local_browser" in task.get("requires", [])
                             for outcome in task.get("outcomes", []) if outcome["required"])
        checks.extend(("browser", None) for _ in range(2 * browser_checks))
        if self.budget.settings.get("max_seconds") is None and self.deadline_budget is None:
            return 0, len(checks)
        identities = {}
        keys = []
        for phase, argv in checks:
            if argv is None:
                keys.append(None)
                continue
            signature = (phase, tuple(argv))
            if signature not in identities:
                identities[signature] = self._verification_key(phase, argv)
            keys.append(identities[signature])
        return self.verification_reserve.required(keys), len(checks)

    def _repair_allowance(self, extra_seconds=0, extra_steps=0):
        reserve, steps = self._remaining_verification()
        reserve += extra_seconds
        allowance = self.budget.repair_seconds(reserve, steps + extra_steps)
        if self.deadline_budget is not None:
            free = self.deadline_budget.available_after(reserve)
            if free <= 0:
                raise WorkPaused("Only mandatory verification time remains")
            allowance = free if allowance is None else min(allowance, free)
        return allowance

    def _deadline_checkpoint(self, reason):
        self.cancel.set()
        self.state["run_budget"].update(blocker=str(reason))
        for task_id, record in self.state["tasks"].items():
            if record["status"] == "running":
                saved = checkpoint_path(self.root, task_id, record["attempt"])
                record.update(status="paused" if saved.is_file() else "failed", error=str(reason))
                task = next(item for item in self.plan["tasks"] if item["id"] == task_id)
                self._save_handoff(task, "deadline-expired")
        self.state.update(status="paused", error=str(reason))
        if self.deadline_workers_unsettled:
            self.state["reconciliation_required"] = "worker-cancellation-unconfirmed"
        self.transition_goal("paused", "inspect-run-budget", "run_deadline")
        self.event("run_finished", status="paused", reason="run_deadline")
        self.persist()
        return self.state

    @contextmanager
    def _worker_pool(self, active):
        pool = ThreadPoolExecutor(max_workers=self.max_workers)
        try:
            yield pool
        except RunDeadlineExpired:
            self.cancel.set()
            for future in active:
                future.cancel()
            _, unfinished = wait(active, timeout=self.cancellation_grace)
            self.deadline_workers_unsettled = bool(unfinished)
            raise
        finally:
            pool.shutdown(wait=not self.deadline_workers_unsettled, cancel_futures=self.cancel.is_set())

    def _handoff_identity(self):
        reviewed = any(row["status"] == "merged" for row in self.state["tasks"].values())
        goal = self.plan["goal"]
        return {
            "current_spec": self.plan["spec"],
            "current_goal_sha256": digest({key: goal[key] for key in ("objective", "success_criteria")}),
            "current_revision": revision(self.state["integration_path"]) if reviewed else None,
        }

    def _save_handoff(self, task, blocker):
        record = self.state["tasks"][task["id"]]
        attempt = record["attempt"]
        directory = Path(record["path"])
        try:
            identity = self._handoff_identity()
            role = task.get("role", "implementer")
            selection = self.worker_routes.get(role, {})
            route = selection.get("backend")
            kind = "local_checkpoint" if route == "local" else continuation_kind(self.worker)
            route_capabilities = capability_report(selection)["capabilities"]
            artifacts = [f"path-sha256:{hashlib.sha256(path.encode()).hexdigest()}"
                         for path in changed_paths(directory, record["base_head"])[:16] if owns(path, task["paths"])]
            statuses = self.checked_criteria.get((task["id"], attempt), {})
            criteria = [{"id": item["id"], "status": statuses.get(item["id"], "pending")}
                        for item in task.get("outcomes", [])]
            handoff = create_handoff(
                spec=identity["current_spec"], goal_sha256=identity["current_goal_sha256"],
                task_id=task["id"], attempt=attempt, criteria=criteria,
                verified_revision=identity["current_revision"], changed_artifacts=artifacts,
                blockers=[blocker], next_action="inspect-checkpoint" if blocker == "deadline-expired" else "resume-task",
                capabilities=[name for name, value in route_capabilities.items() if value["status"] == "available"],
                continuation_kind=kind,
            )
            path = HandoffStore(self.root, self.state["run_id"]).save(task["id"], attempt, handoff, **identity)
            record["handoff"] = path.relative_to(self.root).as_posix()
        except (OSError, RuntimeError, ValueError):
            record["handoff_error"] = "handoff-unavailable"

    def _read_handoff(self, task, record):
        if not record.get("handoff"):
            return None
        prior = re.fullmatch(r"handoffs/[a-z][a-z0-9-]{0,39}/([1-9][0-9]*)\.json", record["handoff"])
        if prior is None:
            raise ValueError("Invalid saved handoff reference")
        handoff = HandoffStore(self.root, self.state["run_id"]).read(
            task["id"], int(prior.group(1)), **self._handoff_identity(),
        )
        return handoff if handoff is not None and not handoff["stale"] else None

    def write_goal(self):
        goal = self.state["goal"]
        if self.goal_store is not None and goal.get("id"):
            self.goal_store.record_run(self.repo, goal, self.state["run_id"])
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
        self.event("goal_updated", reason=event, status=status, next_action=next_action,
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
        from .project_view import register_project_run

        save_json(self.root / "plan.json", self.plan)
        register_project_run(self.repo, run_id, self.root)
        locks = {f".vanguard/resources/{name}" for task in self.plan["tasks"]
                 for name in task.get("exclusive_resources", [])}
        paths = sorted(set(self._plan_paths()) | locks)
        self._write_coordination_status("waiting", run_id, paths)
        self.event("coordination_waiting", status="waiting")

        def waiting(conflicts, waited):
            self.queue_wait_seconds = waited
            self._write_coordination_status("waiting", run_id, paths,
                                            conflicts=conflicts, waited_seconds=waited)

        try:
            limits = {"deadline": self.deadline, "cancel_event": self.cancel} if self.deadline_budget is not None else {}
            lease = self.coordination.acquire(
                run_id, self.root, paths,
                wait_seconds=self.coordination_wait_seconds, on_wait=waiting, **limits,
            )
        except CoordinationConflict as error:
            self._check_deadline()
            self._write_coordination_status("blocked", run_id, paths,
                                            conflicts=error.conflicts, waited_seconds=error.waited_seconds)
            self.event("coordination_blocked", status="blocked")
            raise
        except BaseException:
            self._write_coordination_status("aborted", run_id, paths)
            raise
        self.coordination_lease = lease
        lease.start_heartbeat()
        self._write_coordination_status("active", run_id, paths)
        self.event("coordination_acquired", status="active")

    def _release_coordination(self, status="released"):
        lease = self.coordination_lease
        if lease is None:
            return
        try:
            lease.release()
        finally:
            self._write_coordination_status(status, lease.run_id, lease.record["paths"])
            self.coordination_lease = None
            self.event("coordination_released", status=status)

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
            time_seconds=self.envelope_timeout,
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

    def worker_selection(self, task):
        runtime = self.runtime or {}
        role = task.get("role", "implementer")
        return self.worker_routes.get(role) or runtime.get("routes", {}).get(role) or runtime.get("selected", {})

    def validated_routes(self):
        from .claude import ClaudeWorker
        from .opencode_adapter import OpenCodeWorker
        classified = [task for task in self.plan["tasks"] if "classification" in task]
        if not classified:
            return {}
        self.classified_skills_root = self.skills_root or Path(__file__).resolve().parents[2] / ".agents" / "skills"
        catalog = build_catalog(self.classified_skills_root)
        direct_backend = next((name for cls, name in (
            (LocalWorker, "local"), (HermesWorker, "hermes"), (CodexWorker, "codex"),
            (OpenCodeWorker, "opencode"), (ClaudeWorker, "claude"),
        ) if isinstance(self.worker, cls)), None)
        routes = {}
        for task in classified:
            backend = self.worker_selection(task).get("backend", direct_backend)
            if backend not in ("local", "hermes", "codex", "opencode", "claude"):
                raise ContractError(f"{task['id']}: unsupported worker backend {backend!r}")
            if direct_backend and backend != direct_backend:
                raise ContractError(f"{task['id']}: selected backend {backend} does not match {direct_backend}")
            validate_task_route(task, backend, catalog)
            routes[task["id"]] = {"backend": backend, "skills": list(task.get("skills", [])),
                                  "classification": deepcopy(task["classification"])}
        return routes

    def initialize(self):
        routes = self.validated_routes()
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
            self.evaluation = Evaluation(self.root, self.state["run_id"])
            if self.state["plan_hash"] != self.fingerprint or self.state["repo"] != str(self.repo):
                raise ValueError("Resume requires the original repository and unchanged plan")
            adapter_hash = self.configured_runtime.fingerprint if self.configured_runtime else None
            if self.state.get("adapter_hash") != adapter_hash:
                raise ValueError("Resume requires the original runtime adapter settings")
            saved_policy = self.state.get("check_policy", {"backend": "native", "image": None, "inherit_env": False})
            if saved_policy != self.check_policy:
                raise ValueError("Resume requires the original check execution policy")
            assert_project_current(self.repo, self.state["base"], self._plan_paths())

            for tid, route in routes.items():
                if self.state["tasks"][tid].get("route") != route:
                    raise ContractError(f"{tid}: resume requires the original classified worker route")
            from .reconciliation import app_operation_blocker, dispatch_resume_blocker

            if app_blocker := app_operation_blocker(self.root):
                raise ValueError(app_blocker["next_action"])
            if dispatch_blocker := dispatch_resume_blocker(self.root):
                raise ValueError(dispatch_blocker["next_action"])
            self.envelopes.initialize(self.state, resume=True)
            self._resume_budget(self.run_budget_seconds)
            integration = Path(self.state["integration_path"])
            bootstrap = self.state.get("integration_initialized") is False
            if not bootstrap:
                if git(integration, "status", "--porcelain"):
                    raise ValueError("Integration worktree has uncommitted changes; inspect it before resuming")
                if git(integration, "rev-parse", "HEAD") != self.state["integration_head"]:
                    raise ValueError("Integration HEAD changed outside the runner; inspect state before resuming")
            for tid, t in self.state["tasks"].items():
                saved = checkpoint_path(self.root, tid, t.get("attempt", 0))
                if t["status"] == "running" and "_learning_attempt" in t:
                    t["_learning_attempt"]["checks"] = {"passed": None, "failed": None}
                handoff = self.root / "evidence" / f"handoff-{tid}-{t.get('attempt', 0)}.json"
                completed = self.root / "evidence" / f"{tid}-{t.get('attempt', 0)}.json"
                budget_paused = t["status"] == "paused" and any(
                    word in t.get("error", "").lower() for word in ("budget", "stop requested"))
                if (t["status"] in ("running", "paused") and (saved.exists() or handoff.exists()
                        or completed.exists() or budget_paused) and not self.retry_failed):
                    t.update(status="pending", continue_worktree=True)
                    t.pop("error", None)
                    continue
                if t["status"] == "running":
                    t.update(status="failed", error="Interrupted; inspect saved worktree then resume --retry-failed")
                    self.queue_episode(tid, "unknown")
                if self.retry_failed and t["status"] == "paused":
                    self.queue_episode(tid, "unknown")
                if self.retry_failed and t["status"] in ("failed", "blocked", "paused"):
                    t.update(status="pending")
                    t.pop("continue_worktree", None)
                    t.pop("error", None)
            self.normalize_saved_goal()
            self.persist()
            self._acquire_coordination(self.state["run_id"])
            if bootstrap:
                self._create_integration(self.state["base"])
            self._ensure_control_plane(self.state["run_id"], self.state["base"])
            return
        if self.resume:
            raise ValueError("No saved run to resume")
        run_id = uuid.uuid4().hex[:12]
        planned_base = git(self.repo, "rev-parse", "HEAD")
        expected_base = (self.runtime or {}).get("base_head") if isinstance(self.runtime, dict) else None
        if expected_base and planned_base != expected_base:
            raise ValueError("Project HEAD changed after planning; prepare a fresh task")
        if self.deadline_budget is None:
            self._acquire_coordination(run_id)
        base = planned_base
        branch = f"vanguard/{run_id}/integration"
        integration = self.root / "integration"
        goal = dict(self.plan["goal"])
        goal.update(status="active", revision=0, history=[{
            "at": datetime.now(timezone.utc).isoformat(), "event": "run_started",
            "status": "active", "next_action": goal["next_action"], "revision": 0,
        }])
        self.state = {"run_id": run_id, "repo": str(self.repo), "base": base,
                      "started_at": time.time(), "fingerprint_seconds": self.fingerprint_seconds,
                      "plan_hash": self.fingerprint, "integration_branch": branch,
                      "integration_path": str(integration), "integration_head": base,
                      "status": "running", "goal": goal, "check_policy": self.check_policy,
                      "control_plane": {"version": 1, "envelope": "run-envelope.json",
                                        "log": "control-plane.jsonl"},
                      "tasks": {t["id"]: {"status": "pending", "attempt": 0}
                                for t in self.plan["tasks"]}}
        if self.configured_runtime:
            self.state["adapter_hash"] = self.configured_runtime.fingerprint
        from .provenance import capture_environment

        self.state["environment"] = capture_environment()
        if self.deadline_budget is not None:
            self.state["integration_initialized"] = False
            self.state["run_budget"] = {"version": 1, "run_budget_seconds": self.run_budget_seconds,
                                        **self.deadline_budget.snapshot()}

        for tid, route in routes.items():
            self.state["tasks"][tid]["route"] = route
        self.envelopes.initialize(self.state, resume=False)
        save_json(self.root / "plan.json", self.plan)
        (self.root / "SPEC.md").write_text(self.plan["spec"] + "\n", encoding="utf-8")
        if self.plan.get("spec_routing") is not None:
            from .knowledge import knowledge_xml

            write_bytes(self.root / "specification.md", self.plan["spec"].encode("utf-8"))
            write_bytes(self.root / "knowledge.xml", knowledge_xml(
                self.plan["spec"], "specification", self.plan["spec_routing"],
                [item["id"] for item in self.plan["tasks"]]).encode("utf-8"))
        self.write_goal()
        self.persist()
        self._ensure_control_plane(run_id, base)
        if self.deadline_budget is not None:
            self._acquire_coordination(run_id)
        self._create_integration(base)

    def _create_integration(self, base):
        self._check_deadline()
        if git(self.repo, "rev-parse", "HEAD") != base or git(self.repo, "status", "--porcelain"):
            raise ValueError("Project changed while waiting for coordination; prepare a fresh task")
        self._check_deadline()
        git(self.repo, "worktree", "add", "-b", self.state["integration_branch"],
            self.state["integration_path"], base)
        if self.deadline_budget is not None:
            self.state["integration_initialized"] = True
            self.persist()

    def prepare(self, task):
        record = self.state["tasks"][task["id"]]
        record.pop("blocker_code", None)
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

    def _heartbeat_path(self, key):
        task_id, attempt = key
        return self.root / "worker-heartbeats" / f"{task_id}-{attempt}.json"

    def _previous_heartbeat_sequence(self, key):
        # A resumed attempt reuses the display counter only, never the phase or freshness.
        path = self._heartbeat_path(key)
        try:
            if path.parent.resolve() == path.parent and not path.is_symlink():
                snapshot = json.loads(path.read_text(encoding="utf-8"))
                if (isinstance(snapshot, dict) and snapshot.get("run_id") == self.state["run_id"]
                        and (snapshot.get("task_id"), snapshot.get("attempt")) == key
                        and type(snapshot.get("sequence")) is int and snapshot["sequence"] > 0):
                    return snapshot["sequence"]
        except (OSError, ValueError, RuntimeError):
            pass
        return 0

    def _publish_worker_heartbeat(self, key, phase, sequence):
        path = self._heartbeat_path(key)
        task_id, attempt = key
        try:
            if path.parent.resolve() != path.parent:
                return sequence
            save_json(path, {"run_id": self.state["run_id"], "task_id": task_id, "attempt": attempt,
                             "phase": phase, "sequence": sequence + 1,
                             "observed_at_utc": datetime.now(timezone.utc).isoformat()})
        except (OSError, ValueError, RuntimeError):
            return sequence  # Diagnostics must not affect the outcome or claim a fresh observation.
        return sequence + 1

    def _tick_worker_heartbeats(self, active, sequences, deadline):
        now = monotonic()
        if now < deadline or any(future.done() for future in active):
            return deadline  # Collect completions before any further waiting snapshots.
        for future, task in active.items():
            if not future.done():
                sequences[future] = self._publish_worker_heartbeat(
                    self.attempt_key(task["id"]), "waiting_worker", sequences[future],
                )
        # Coalesce missed ticks without shifting the monotonic cadence.
        elapsed_ticks = (now - deadline) // _WORKER_HEARTBEAT_INTERVAL
        return deadline + (elapsed_ticks + 1) * _WORKER_HEARTBEAT_INTERVAL

    def start_evaluation(self, task, record, *, resumed=False):
        selection = self.worker_selection(task)
        self.evaluation.start((task["id"], record["attempt"]), selection, record["base_head"],
                              resumed=resumed, route=record.get("route"))
        key = self.attempt_key(task["id"])
        descriptor = attempt_facts(task, selection, self.evidence_class)
        if (descriptor["evidence_class"] == "unknown" and self.runtime
                and selection.get("backend") in {"codex", "hermes", "local", "opencode", "claude"}):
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

    def run_check_command(self, argv, directory, timeout, *, output_limit=32000):
        logs = {"log_root": self.root, "log_secrets": secrets_from_environ()}
        if self.check_backend == "container":
            if output_limit != 32000:
                raise ValueError("Structured quality gates require native checks")
            return run_container_check(argv, directory, timeout, self.check_settings,
                                       cancel=self.budget.stopped, **logs)
        limits = ({"deadline": self.deadline, "cancel_event": self.cancel,
                   "cancellation_grace": self.cancellation_grace}
                  if self.deadline_budget is not None else {})
        return run(argv, directory, timeout, inherit_env=self.checks_inherit_env,
                   cancel=self.budget.stopped, output_limit=output_limit, **limits, **logs)

    def intermediate_check(self, task, phase, index, argv, directory, base, **kwargs):
        targets, reason = [], "mandatory"
        if index in task.get("selectable_checks", []):
            try:
                targets, reason = select_tests(directory, changed_paths(directory, base),
                                               self.plan.get("test_dependencies", {}))
            except (OSError, RuntimeError, UnicodeError):
                reason = "unavailable_diff"
        return self.observe_check(self.attempt_key(task["id"]), phase, index, argv + targets,
                                  directory, selection=reason, targets=targets, **kwargs)

    def observe_check(self, key, phase, index, argv, directory, *, links=None, expected=None,
                      selection="mandatory", targets=None, output_limit=32000):
        self._check_deadline()
        actions = ActionRecoveryStore(self.root / "controller-actions", [*key, phase, index].__repr__())
        pending = actions.read()["pending"]
        if pending is not None:
            current = revision(directory)
            if (self.check_reconciler is None or not actions.matches_intent(pending, argv)
                    or (expected is not None and current != expected)):
                raise UncertainAction("Interrupted controller check requires independent reconciliation")

            def read_back(action):
                result = self.check_reconciler(directory, action, argv)
                if revision(directory) != current:
                    raise RecoveryBlocked("Revision changed during check reconciliation")
                if result.get("status") == "applied":
                    value = result.get("result")
                    if (not isinstance(value, dict) or type(value.get("code")) is not int
                            or type(value.get("timeout")) is not bool
                            or not isinstance(value.get("output"), str)):
                        raise RecoveryBlocked("Invalid independently observed check result")
                return result

            try:
                recovered = actions.reconcile(current, read_back)
            except RecoveryBlocked as error:
                raise UncertainAction(str(error)) from error
            if recovered["status"] == "unknown":
                raise UncertainAction("Interrupted controller check remains unknown")
            if recovered["status"] == "applied":
                result = dict(recovered["result"])
                result["output"] = redact(result["output"], self.redaction_secrets)
                self.evaluation.append(key, kind="check", source="controller", phase=phase,
                                       operation=index, revision=current, revision_after=current,
                                       status="reconciled", code=result["code"], timeout=result["timeout"],
                                       action_id=pending["id"], seconds=0)
                return result
        cache_key = None
        candidate = None
        task_opt_in = (isinstance(key, tuple) and len(key) == 2 and key[0] is not None
                       and index in self.plan_deduplicable_checks.get(key[0], ()))
        if (phase == "integration"
                and (index in self.deduplicable_integration_checks or task_opt_in)):
            environment = hashlib.sha256(json.dumps(sorted(os.environ.items())).encode()).hexdigest()
            scoped_candidate = revision(directory, ignored_paths=self.cache_scope_paths)
            candidate = expected or {field: scoped_candidate[field]
                                     for field in ("head", "index_sha256", "files_sha256")}
            if {field: scoped_candidate[field] for field in ("head", "index_sha256", "files_sha256")} != candidate:
                raise RevisionChanged("Candidate changed before reusable integration check", {"code": None})
            toolchain = verified_toolchain(argv)
            if (toolchain is None
                    or (self.check_toolchain_fingerprint is not None
                        and self.check_toolchain_fingerprint != toolchain["fingerprint"])):
                toolchain_fingerprint = None
            else:
                toolchain_fingerprint = toolchain["fingerprint"]
            cache_key = check_key(phase=phase, revision=scoped_candidate, cwd=Path(directory).resolve(),
                                  argv=argv, environment=environment, oracle=self.check_oracle_version,
                                  toolchain=toolchain_fingerprint)
            reused = self.check_cache.get(cache_key)
            if reused is not None:
                if revision(directory, ignored_paths=self.cache_scope_paths) != scoped_candidate:
                    raise RevisionChanged("Candidate changed before reused integration check", reused.result)
                self.evaluation.append(key, kind="check", source="controller", phase=phase,
                                       operation=index, revision=candidate, base=None,
                                       location="integration", argv=["[redacted]"] * len(argv),
                                       attempts=links, status="reused", code=reused.result["code"],
                                       seconds=0.0, timeout=bool(reused.result.get("timeout")),
                                       revision_after=candidate, original_check_id=reused.original_event_id,
                                       original_check_ref=reused.original_check_ref,
                                       ignored_scope_sha256=scoped_candidate["ignored_scope_sha256"])
                self._check_deadline()
                return dict(reused.result)
        self.budget.take("check")
        def execute():
            remaining = self.budget.remaining()
            timeout = min(self.timeout, remaining) if remaining is not None else self.timeout
            if phase in ("acceptance", "integration", "final", "diagnostic"):
                timeout = min(timeout, self.budget_settings.get("verification_check_seconds", timeout))
            settings = self.budget.settings
            budget = {"remaining_seconds": remaining, "steps_used": self.budget.data["steps"],
                      "max_steps": settings.get("max_steps")}
            completed = [tid for tid, task_state in self.state["tasks"].items()
                         if task_state["status"] == "merged"]
            action_id = actions.begin(phase=phase, revision=revision(directory), intent=argv,
                                      budget=budget, completed=completed)
            result = (self.run_check_command(argv, directory, timeout) if output_limit == 32000 else
                      self.run_check_command(argv, directory, timeout, output_limit=output_limit))
            if result.get("cancelled"):
                raise WorkPaused("Run stop requested during check; resume to rerun the check")
            if self.redaction_secrets or self.plan.get("plan_contract") == "outcomes-v1":
                result["output"] = redact(result["output"], self.redaction_secrets)
            actions.finish(action_id, result)
            return result

        started = time.monotonic()
        try:
            result = self.evaluation.observe(
                key, phase, index, directory, execute,
                argv=argv, stable=phase != "red", links=links, expected=expected,
                stable_paths=self.cache_scope_paths if phase == "integration" else (),
                expected_scope_hash=(scoped_candidate["ignored_scope_sha256"] if cache_key is not None else None),
            )
        except RevisionChanged:
            self.count_episode_check(key, "failed")
            raise
        if self.verification_reserve is not None and phase in ("acceptance", "integration", "final"):
            if self.budget.settings.get("max_seconds") is not None or self.deadline_budget is not None:
                self.verification_reserve.observe(
                    self._verification_key(phase, argv), time.monotonic() - started,
                    passed=result["code"] == 0 and not result.get("timeout"))
        if cache_key is not None:
            _, manifest = self.evaluation.read(*key)
            latest = manifest["events"][-1]
            if (latest.get("status") == "completed" and latest.get("revision_after") == candidate
                    and latest.get("ignored_scope_sha256_after") == scoped_candidate["ignored_scope_sha256"]):
                self.check_cache.record(cache_key, result, latest.get("id"), key)
        self._check_deadline()
        self.count_episode_check(key, "passed" if result["code"] == 0 and not result.get("timeout") else "failed")
        self.event("check_completed", task=key[0], phase=phase, index=index,
                   selection=selection, targets=targets or [], seconds=result.get("seconds"),
                   code=result["code"], timeout=bool(result.get("timeout")))
        return result

    def run_quality_gates(self, key, phase, directory, base, candidate=None, links=None):
        from .quality_gates import baseline_runner, evaluate_gates

        settings = self.quality_settings.get("gates", {})
        if not settings.get("enabled"):
            return None
        if self.check_backend != "native":
            raise ValueError("Quality baselines currently require native checks")

        def candidate_check(argv, index):
            try:
                return self.observe_check(key, phase, 30000 + index, argv, directory, links=links,
                                          expected=candidate, output_limit=8 * 1024 * 1024)
            except OSError as error:
                return {"code": 127, "output": f"Unable to start check: {error}", "timeout": False}

        def baseline_check(argv, checkout):
            self.budget.take("check")
            remaining = self.budget.remaining()
            timeout = min(self.timeout, remaining) if remaining is not None else self.timeout
            try:
                result = self.run_check_command(argv, checkout, timeout, output_limit=8 * 1024 * 1024)
            except OSError as error:
                result = {"code": 127, "output": f"Unable to start check: {error}", "timeout": False}
            if result.get("cancelled"):
                raise WorkPaused("Run stop requested during quality baseline")
            result["output"] = redact(result["output"], self.redaction_secrets)
            return result

        with baseline_runner(self.repo, base, baseline_check) as baseline:
            report = evaluate_gates(directory, base, settings, candidate_check, baseline)
        report.update(phase=phase, base=base, candidate=candidate)
        target = self.root / "quality-gates" / f"{uuid.uuid4().hex}.json"
        save_json(target, report)
        return {**report, "report": str(target)}

    def run_quality(self, key, phase, directory, base, candidate, links=None):
        settings = self.quality_settings
        checks = (settings.get("final_checks", []) if phase == "final" else
                  settings.get("after_edit_checks", []) + settings.get("task_checks", []))
        results = []

        def check(argv, index):
            result = self.observe_check(key, phase, 10000 + index, argv, directory,
                                        links=links, expected=candidate)
            if result["code"] or result.get("timeout"):
                raise ValueError(f"Quality check failed: {phase} {index}")
            return result

        for index, item in enumerate(checks):
            check(item["argv"], index)
            results.append({"name": item["name"], "passed": True})
        gates = self.run_quality_gates(key, phase, directory, base, candidate, links)
        if gates:
            if not gates["ok"]:
                raise ValueError(f"Quality gates failed; inspect {gates['report']}")
            results.append({"quality_gates": gates["report"], "passed": True})
        if phase == "final" and settings.get("eval_manifest"):
            for case in load_evals(directory, settings["eval_manifest"], base):
                check(case["argv"], len(results))
                results.append({"eval": case["id"], "kind": case["kind"], "passed": True})
        if phase == "final" and (settings.get("coverage") or settings.get("benchmarks")):
            if self.check_backend != "native":
                raise ValueError("Quality metric artifacts currently require native checks")
            artifact = self.root / "quality-artifacts" / uuid.uuid4().hex
            artifact.mkdir(parents=True)
            coverage = settings.get("coverage")
            if coverage:
                target = artifact / "coverage.json"
                argv = [str(target) if part == "{coverage_file}" else part for part in coverage["argv"]]
                check(argv, len(results))
                report = json.loads(target.read_text(encoding="utf-8-sig"))
                suffixes = coverage.get("suffixes", [".py"])
                measured = changed_coverage(changed_lines(directory, base, suffixes), report, suffixes)
                results.append({"coverage": measured})
                save_json(artifact / "report.json", results)
                if measured["percent"] is not None and measured["percent"] < coverage["minimum"]:
                    raise ValueError("Changed-line coverage is below the configured minimum")
            for bench in settings.get("benchmarks", []):
                target = artifact / f"benchmark-{len(results)}.json"
                argv = [str(target) if part == "{benchmark_file}" else part for part in bench["argv"]]
                check(argv, len(results) + 1)
                measured = compare_benchmarks(git_document(directory, base, bench["baseline"]),
                                              json.loads(target.read_text(encoding="utf-8-sig")),
                                              bench["max_regression"])
                results.append({"benchmark": bench["name"], **measured})
                save_json(artifact / "report.json", results)
                if not measured["ok"]:
                    raise ValueError(f"Benchmark regression: {bench['name']}")
            save_json(artifact / "report.json", results)
        return results
    def count_episode_check(self, key, outcome):
        observation = self.attempt_observations.get(key)
        if observation is not None and observation[1][outcome] is not None:
            observation[1][outcome] += 1

    def record_strict_outcomes(self, task, checks, candidate, directory, worker, *, integration=False):
        if self.plan.get("plan_contract") != "outcomes-v1":
            return
        task_id, attempt = self.attempt_key(task["id"])
        store = OutcomeStore(self.root, self.state["run_id"])
        collector = ArtifactCollector(self.root)
        for outcome in task["outcomes"]:
            verification = next((item for item in task["verification"]
                                 if item["outcome_id"] == outcome["id"]), None)
            if "local_browser" in task["requires"] and outcome["required"]:
                self.budget.take("check")
                binding = dict(task_id=task_id, attempt=attempt, criterion_id=outcome["id"],
                               revision=candidate, expected=outcome["criterion"])
                entry = AppRuntime.verify_browser(
                    self.root, self.state["run_id"], directory, self.browser_observer,
                    binding=binding, secrets=self.redaction_secrets,
                    command_ok=verification is not None and checks[verification["check_index"]]["code"] == 0,
                    worker_verdict=worker.get("verdict") if isinstance(worker, dict) else None,
                )
                verdict = entry["verdict"]
                if not integration:
                    self.checked_criteria.setdefault((task_id, attempt), {})[outcome["id"]] = verdict
                checks.append({"task": task_id, "code": 0 if verdict == "pass" else 1, "status": verdict,
                               "output": f"{outcome['id']} expected {entry['expected']}, observed {entry['observed']}",
                               "log_ref": entry["artifacts"][0]["path"]})
                continue
            if integration:
                continue
            if verification is None:
                verdict, observed, check = "unknown", "No controller check is bound", None
            else:
                check = checks[verification["check_index"]]
                verdict = "pass" if check["code"] == 0 else "fail"
                self.checked_criteria.setdefault((task_id, attempt), {})[outcome["id"]] = verdict
                observed = f"Controller check exit code: {check['code']}"
            safe_observation = {
                "version": 1,
                "run_id": self.state["run_id"],
                "task_id": task_id,
                "attempt": attempt,
                "criterion_id": outcome["id"],
                "revision": candidate,
                "observer": "controller",
                "verdict": verdict,
                "check_index": verification["check_index"] if verification else None,
                "check_status": check.get("status") if check else "missing",
                "exit_code": check.get("code") if check else None,
            }
            pointer = collector.collect(
                json.dumps(safe_observation, sort_keys=True, separators=(",", ":")).encode("utf-8"),
                name=f"outcome-{task_id}-{attempt}-{outcome['id']}-{time.time_ns()}.json",
                media_type="application/json", collector="controller-check",
            )
            store.record(
                task_id=task_id, attempt=attempt, criterion_id=outcome["id"],
                revision=candidate, verdict=verdict, observer="controller",
                expected=outcome["criterion"], observed=observed, artifacts=[pointer],
            )

    def perform(self, task, directory):
        record = self.state["tasks"][task["id"]]
        envelope = self.envelopes.tasks.get(task["id"])
        if envelope is not None:
            for path in envelope["allowed_paths"]:
                if not (directory / path).resolve().is_relative_to(directory.resolve()):
                    raise ValueError("Control plane envelope path resolves outside the worker worktree")
        base = record.get("base_head") or git(directory, "rev-parse", "HEAD")
        handoff_path = self.root / "evidence" / f"handoff-{task['id']}-{record['attempt']}.json"
        completed_path = self.root / "evidence" / f"{task['id']}-{record['attempt']}.json"
        if record.get("continued") and completed_path.exists():
            completed = json.loads(completed_path.read_text(encoding="utf-8"))
            if completed.get("commit"):
                if git(directory, "rev-parse", "HEAD") != completed["commit"] or git(directory, "status", "--porcelain"):
                    raise ValueError("Completed worker worktree changed before integration")
                return completed
        handoff = None
        if record.get("continued") and handoff_path.exists():
            handoff = json.loads(handoff_path.read_text(encoding="utf-8"))
            if revision(directory) != handoff["candidate"]:
                raise ValueError("Worker candidate changed after checkpoint")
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
                reason, error_type = classify_check(red)
                raise ObservedFailure("RED gate did not reproduce the expected failing behavior",
                                      reason, error_type)
        goal_context = {key: self.state["goal"][key]
                        for key in ("objective", "success_criteria", "status", "next_action", "source")}
        recall = self.memory.recall(str(self.repo), query=task["title"], limit=3)
        if self.auxiliary_router is not None:
            recall["facts"] = self.auxiliary_router.rank(str(self.repo), task["title"], recall["facts"])
        spec_hash = hashlib.sha256(self.plan["spec"].encode()).hexdigest()
        lessons = self.memory.recall_verified_learning(str(self.repo), spec_hash)
        recall["facts"] = [{"id": row["id"], "kind": row["kind"], "content": row["content"],
                            "evidence": "approved:" + row["id"]} for row in lessons[:3]] + recall["facts"]
        recall["facts"] = recall["facts"][:3]
        if recall["status"] == "degraded":
            self.event("memory_degraded", task=task["id"], source=recall["source"])
        skills_root = self.classified_skills_root if "route" in record else self.skills_root
        context = {"spec": self.plan["spec"], "goal": goal_context, "run_dir": str(self.root),
                   "project_root": str(self.repo),
                   "attempt": self.state["tasks"][task["id"]]["attempt"],
                   "cancel": self.cancel,
                   "budget_step": lambda kind: self.budget.take(kind, task.get("role", "implementer")),
                   "process_cancel": self.budget.stopped,
                   "report": lambda event, **fields: self.event(event, task=task["id"], **fields),
                   "skills_root": str(skills_root) if skills_root else None,
                   "timeout": self.timeout, "run_check": self.run_check_command,
                   "memory": recall["facts"], "reconcile_action": self.worker_reconciler,
                   "recovery_context": lambda: {
                       "budget": {"remaining_seconds": self.budget.remaining(),
                                  "steps_used": self.budget.data["steps"],
                                  "max_steps": self.budget.settings.get("max_steps")},
                       "completed": [tid for tid, state in self.state["tasks"].items()
                                     if state["status"] == "merged"]}}
        if self.plan.get("spec_routing") is not None:
            from .knowledge import verify_scoped_artifacts

            spec_path = self.root / "specification.md"
            verify_scoped_artifacts(self.root, self.plan)
            context.update(spec_routing=self.plan["spec_routing"], spec_path=str(spec_path),
                           task_ids=[item["id"] for item in self.plan["tasks"]])
        gates = self.quality_settings.get("gates", {})
        if gates.get("enabled"):
            context["quality_gates"] = gates
        if self.plan.get("intake"):
            context["intake"] = self.plan["intake"]
        if self.deadline_budget is not None:
            context.update(deadline=self.deadline, cancellation_grace=self.cancellation_grace)
        if self.resume:
            prior = self._read_handoff(task, record)
            if prior is not None:
                context["handoff"] = prior
        self._check_deadline()
        if (self.quality_settings.get("after_edit_checks") or
                self.quality_settings.get("gates", {}).get("enabled") and self.quality_settings["gates"].get("after_edit")):
            def after_edit():
                results = []
                for index, item in enumerate(self.quality_settings.get("after_edit_checks", [])):
                    result = self.observe_check(self.attempt_key(task["id"]), "acceptance", 20000 + index,
                                                item["argv"], directory)
                    results.append({"name": item["name"], "code": result["code"],
                                    "output": result["output"][-1200:]})
                gates = self.quality_settings.get("gates", {})
                if gates.get("enabled") and gates.get("after_edit"):
                    report = self.run_quality_gates(self.attempt_key(task["id"]), "acceptance", directory, self.state["base"])
                    results.append({"name": "quality-gates", "code": 0 if report["ok"] else 1,
                                    "output": json.dumps(report, ensure_ascii=False)[-1200:]})
                return results

            context["after_edit"] = after_edit
        worker_task = deepcopy(task)
        dispatch = None
        if envelope is not None:
            context["envelope"] = deepcopy(envelope)
            observable_tools = (tuple(schema["function"]["name"] for schema in SPECIALIZED_TOOLS.values())
                                if "route" in record else ())
            task_role = task.get("role", "implementer")
            role_cost_limit = self.budget_settings.get("role_max_cost", {}).get(task_role)
            role_task_ids = {item["id"] for item in self.plan["tasks"]
                             if item.get("role", "implementer") == task_role}
            dispatch = TaskDispatch(self.dispatch_journal, envelope, record["envelope_sha256"],
                                    record["attempt"],
                                    ((self.plan.get("risk_review") or {}).get("human_gate_required")
                                     or (task.get("risk_review") or {}).get("human_gate_required")),
                                    self.budget_settings.get("max_cost"), role_cost_limit, role_task_ids,
                                    observable_tools=observable_tools)
            context["dispatch_policy"] = dispatch
            def invoke_worker():
                return dispatch.invoke("worker", lambda: self.worker(worker_task, directory, context),
                                       billable=envelope["backend"] != "local")
        else:
            def invoke_worker():
                return self.worker(worker_task, directory, context)
        role = task.get("role", "implementer")
        route = self.worker_routes.get(role, {})
        repair_budget = route.get("verified_repair_attempts", 0)
        if type(repair_budget) is not int or not 0 <= repair_budget <= 3:
            raise ValueError("verified_repair_attempts must be an integer from 0 to 3")
        if repair_budget and route.get("backend") not in ("codex", "hermes", "opencode", "claude"):
            raise ValueError("Verified repair requires an external worker that accepts controller feedback")
        repair_count = handoff["repair_count"] if handoff else 0
        check_checkpoint = bool(handoff and handoff.get("phase") == "checks")
        if handoff:
            if type(repair_count) is not int or not 0 <= repair_count <= repair_budget:
                raise ValueError("Saved repair count exceeds the configured budget")
            if repair_count and not check_checkpoint:
                context["verification_feedback"] = handoff["evidence"]["repairs"][-1]["feedback"]
                context["repair_index"] = repair_count
        while True:
            if handoff:
                evidence = handoff["evidence"]
                handoff = None
                repair_record = evidence.get("repairs", [])[-1] if repair_count else None
            ran_worker = not check_checkpoint
            if not check_checkpoint:
                original_deadline = context.get("deadline")
                if repair_count:
                    allowance = self._repair_allowance()
                    if allowance is not None:
                        repair_deadline = time.monotonic() + allowance
                        context["deadline"] = min(original_deadline, repair_deadline) if original_deadline else repair_deadline
                self.budget.take("worker", role)
                phase = "worker" if repair_count == 0 else "verification_repair"
                try:
                    result = self.evaluation.observe(self.attempt_key(task["id"]), phase, "invoke", directory,
                                                     invoke_worker, source="worker")
                finally:
                    if original_deadline is None:
                        context.pop("deadline", None)
                    else:
                        context["deadline"] = original_deadline
                if envelope is not None:
                    from .reconciliation import candidate_dispatch

                    with self.dispatch_journal.lock:
                        rows = [row for row in self.dispatch_journal.rows if row["task_id"] == task["id"]
                                and row["attempt"] == record["attempt"]]
                        evidence["dispatch_sha256"] = candidate_dispatch(
                            self.root, self.state, task["id"], record["attempt"], envelope, digest(rows))
                repair_record = evidence.get("repairs", [])[-1] if repair_count else None
                if repair_record is None:
                    evidence["worker"] = result
                    evidence["git_after_worker"] = git_snapshot(directory)
                else:
                    repair_record["worker"] = result
                    repair_record["git_after_worker"] = git_snapshot(directory)
            check_checkpoint = False
            self._check_deadline()
            self.observe_scope(task, directory, base, "post_worker")
            if (self.configured_runtime and ran_worker
                    and self.configured_runtime.tasks.get(task["id"])):
                def before_action():
                    self._check_deadline()
                    self.budget.take("tool", task.get("role", "implementer"))

                correlation = (dispatch.begin("controller_action", tool="controller.application")
                               if dispatch else None)
                try:
                    self.configured_runtime.run_actions(directory, self.root / "application-actions",
                                                        task["id"], revision(directory),
                                                        before_action=before_action)
                except RecoveryBlocked as error:
                    if dispatch:
                        dispatch.finish(correlation, "error")
                    raise WorkPaused(str(error)) from error
                except BaseException:
                    if dispatch:
                        dispatch.finish(correlation, "error")
                    raise
                else:
                    if dispatch:
                        dispatch.finish(correlation, "returned")
                        from .reconciliation import candidate_dispatch

                        with self.dispatch_journal.lock:
                            rows = [row for row in self.dispatch_journal.rows if row["task_id"] == task["id"]
                                    and row["attempt"] == record["attempt"]]
                            if (len(rows) < 2 or digest(rows[:-2]) != evidence["dispatch_sha256"]
                                    or any(row["correlation_id"] != correlation for row in rows[-2:])):
                                raise ValueError("Candidate dispatch evidence changed during application action")
                            evidence["dispatch_sha256"] = candidate_dispatch(
                                self.root, self.state, task["id"], record["attempt"], envelope, digest(rows))
                self._check_deadline()
                self.observe_scope(task, directory, base, "post_application")
            if changed_paths(directory):
                git(directory, "add", "-A")
            self.observe_scope(task, directory, base, "candidate")
            git(directory, "diff", "--cached", "--check")
            candidate = revision(directory)
            tree = git(directory, "write-tree")
            save_json(handoff_path, {"candidate": candidate, "evidence": evidence,
                                     "repair_count": repair_count, "phase": "checks"})
            checks = [self.intermediate_check(task, "acceptance", index, argv, directory, base,
                                         expected=candidate)
                      for index, argv in enumerate(task["checks"])]
            quality_checks = (self.quality_settings.get("after_edit_checks", [])
                              + self.quality_settings.get("task_checks", []))
            checks.extend(self.observe_check(self.attempt_key(task["id"]), "acceptance", 10000 + index,
                                             item["argv"], directory, expected=candidate)
                          for index, item in enumerate(quality_checks))
            gates = self.run_quality_gates(self.attempt_key(task["id"]), "acceptance", directory, self.state["base"], candidate)
            if gates:
                checks.append({"code": 0 if gates["ok"] else 1, "timeout": False,
                               "output": json.dumps(gates, ensure_ascii=False)[-12000:]})
            self.record_strict_outcomes(task, checks, candidate, directory,
                                        (repair_record or evidence).get("worker"))
            if repair_record is None:
                evidence["checks"] = checks
                evidence["git_after_checks"] = git_snapshot(directory)
            else:
                repair_record["checks"] = checks
                repair_record["git_after_checks"] = git_snapshot(directory)
                evidence["checks"] = checks
                evidence["git_after_checks"] = repair_record["git_after_checks"]
            evidence_path = self.root / "evidence" / f"{task['id']}-{self.state['tasks'][task['id']]['attempt']}.json"
            save_json(evidence_path, evidence)
            failures = [index for index, check in enumerate(checks) if check["code"] != 0]
            if failures:
                if repair_count >= repair_budget:
                    error = ("Task acceptance checks still fail after the bounded repair; inspect evidence"
                             if repair_count else "Task acceptance check failed; inspect evidence")
                    failed = checks[failures[0]]
                    reason, error_type = classify_check(failed)
                    raise ObservedFailure(error, reason, error_type)
                feedback_task = {**task, "checks": task["checks"] + [item["argv"] for item in quality_checks]
                                 + ([["quality-gates"]] if gates else [])}
                exclusion = None
                if repair_count and not observed_progress(evidence["repairs"][-1]["checks_before_repair"], checks):
                    before = evidence["repairs"][-1]["checks_before_repair"]
                    index = failures[0]
                    signature = failure_signature(checks[index])
                    if (index < len(before) and index < len(feedback_task["checks"])
                            and signature is not None and signature == failure_signature(before[index])):
                        limit = self.budget_settings.get("verification_check_seconds", self.timeout)
                        self._repair_allowance(extra_seconds=limit, extra_steps=1)
                        reproduced = self.observe_check(self.attempt_key(task["id"]), "diagnostic", index,
                                                        feedback_task["checks"][index], directory, expected=candidate)
                        if failure_signature(reproduced) == signature:
                            exclusion = {"reason": "one_off_failure_reproduced", "check_index": index,
                                         "failure_sha256": signature, "revision": candidate}
                    if exclusion is None:
                        evidence["retry_stopped"] = {"reason": "no_verified_progress"}
                        save_json(evidence_path, evidence)
                        raise WorkPaused("No verified progress or reproducible diagnosis; inspect saved evidence")
                feedback = failed_check_feedback(feedback_task, checks)
                previous = [item["diagnosis"] for item in evidence.get("repairs", []) if "diagnosis" in item]
                diagnosis = RetryStrategy().decide(checks, previous)
                if exclusion:
                    diagnosis["verified_exclusion"] = exclusion
                if self.auxiliary_router is not None:
                    failed = checks[failures[0]]
                    baseline = "timeout" if failed.get("timeout") else "check"
                    diagnosis["category_hint"] = self.auxiliary_router.classify(
                        str(self.repo), failed.get("output", ""), baseline)
                    diagnosis["routing_evidence"] = self.auxiliary_router.report
                if not diagnosis["retry"]:
                    evidence["retry_stopped"] = diagnosis
                    save_json(evidence_path, evidence)
                    reason, error_type = classify_check(checks[failures[0]])
                    raise ObservedFailure("No new diagnostic hypothesis; inspect saved evidence", reason, error_type)
                feedback["diagnostic_hypothesis"] = diagnosis["hypothesis"]
                feedback["diagnostic_instruction"] = diagnosis["instruction"]
                repair_count += 1
                evidence.setdefault("repairs", []).append({"attempt": repair_count,
                                                           "diagnosis": diagnosis,
                                                           "checks_before_repair": checks,
                                                           "feedback": feedback,
                                                           "git_before": git_snapshot(directory)})
                save_json(evidence_path, evidence)
                context["verification_feedback"] = feedback
                context["repair_index"] = repair_count
                save_json(handoff_path, {"candidate": candidate, "evidence": evidence,
                                         "repair_count": repair_count, "phase": "worker"})
                self.event("verification_repair_started", task=task["id"],
                           attempt=self.state["tasks"][task["id"]]["attempt"],
                           repair=repair_count, failed_check_indexes=failures)
                continue
            evidence["quality"] = [{"name": item["name"], "passed": True} for item in quality_checks]
            break
        self.observe_scope(task, directory, base, "pre_commit")
        if envelope is not None:
            from .reconciliation import candidate_dispatch

            if "dispatch_sha256" not in evidence:
                raise ValueError("Missing candidate dispatch fingerprint")
            candidate_dispatch(self.root, self.state, task["id"], record["attempt"], envelope,
                               evidence["dispatch_sha256"])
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
                               commit=evidence["commit"], tree=tree,
                               **({"dispatch_sha256": evidence["dispatch_sha256"]} if envelope is not None else {}))
        save_json(self.root / "evidence" / f"{task['id']}-{self.state['tasks'][task['id']]['attempt']}.json", evidence)
        return evidence

    def _assert_lease_healthy(self):
        """A failed heartbeat means another run may own these paths."""
        lease = self.coordination_lease
        if lease is not None and lease.error:
            raise CoordinationError(
                "The project lease heartbeat failed, so another run may own the same paths: "
                f"{lease.error}")

    def integrate(self, task, evidence):
        self._check_deadline()
        assert_project_current(self.repo, self.state["base"], self._plan_paths())
        self.budget.check()
        self._assert_lease_healthy()
        if task["id"] in self.envelopes.tasks:
            from .reconciliation import candidate_dispatch

            attempt = self.state["tasks"][task["id"]]["attempt"]
            _, manifest = self.evaluation.read(task["id"], attempt)
            anchors = [event for event in manifest["events"] if event.get("kind") == "candidate"
                       and event.get("phase") == "commit" and event.get("status") == "completed"]
            if (len(anchors) != 1 or anchors[0].get("commit") != evidence["commit"]
                    or not evidence.get("dispatch_sha256")
                    or anchors[0].get("dispatch_sha256") != evidence["dispatch_sha256"]):
                raise ValueError("Candidate dispatch anchor does not match the commit")
            candidate_dispatch(self.root, self.state, task["id"], attempt, self.envelopes.tasks[task["id"]],
                               evidence["dispatch_sha256"])
        directory = Path(self.state["integration_path"])
        tip = self.state["integration_head"]
        base_tree = git(directory, "rev-parse", f"{evidence['base']}^{{tree}}")
        task_tree = git(directory, "rev-parse", f"{evidence['commit']}^{{tree}}")
        worker_delta = {"base_tree": base_tree, "task_tree": task_tree,
                        "has_changes": base_tree != task_tree}
        evidence["worker_delta"] = worker_delta
        attempt = self.state["tasks"][task["id"]]["attempt"]
        evidence_path = self.root / "evidence" / f"{task['id']}-{attempt}.json"
        save_json(evidence_path, evidence)
        if not worker_delta["has_changes"]:
            raise ValueError("Task worker produced no changes relative to its base")

        merge_evidence = {"task_commit": evidence["commit"], "worker_delta": worker_delta,
                          "git_before": git_snapshot(directory)}
        try:
            try:
                git(directory, "-c", "user.name=Vanguard", "-c", "user.email=vanguard@localhost",
                    "-c", "core.hooksPath=", "merge", "--no-ff", "--no-commit", evidence["commit"])
            except RuntimeError:
                if git(directory, "ls-files", "-u"):
                    raise IntegrationBlocked("git_conflict", "Git could not combine the task") from None
                raise
            staged_tree = git(directory, "write-tree")
            candidate = revision(directory)
            # Recheck earlier tasks too: a worker may have started from an older tip.
            selected = [t for t in self.plan["tasks"] if t["id"] == task["id"]
                        or self.state["tasks"][t["id"]]["status"] == "merged"]
            checks = []
            for selected_task in selected:
                task_checks = [{"task": selected_task["id"], **self.intermediate_check(
                    selected_task, "integration", index, argv, directory, tip,
                    links=[self.attempt_key(task["id"])], expected=candidate,
                )} for index, argv in enumerate(selected_task["checks"])]
                self.record_strict_outcomes(selected_task, task_checks, candidate, directory,
                                            None, integration=True)
                checks.extend(task_checks)
            merge_evidence["checks"] = checks
            if any(c["code"] for c in checks):
                failed = next(c for c in checks if c["code"])
                reason, error_type = classify_check(failed)
                raise ObservedFailure("Merged task regressed acceptance checks", reason, error_type)
            merge_evidence["quality"] = self.run_quality(
                self.attempt_key(task["id"]), "integration", directory, self.state["base"], candidate,
                links=[self.attempt_key(task["id"])],
            )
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
                self._check_deadline()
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
                if self.run_budget_seconds is not None and not self.resume:
                    self._start_budget(self.run_budget_seconds)
                self.initialize()
                self._check_deadline()
                self.budget = RunBudget(self.root, self.budget_settings, resume=self.resume)
                self.verification_reserve = VerificationReserve(
                    self.root, self.budget_settings.get("verification_check_seconds", self.timeout))
                if (self.budget_settings.get("max_cost") or self.budget_settings.get("role_max_cost")) and not self.envelopes.tasks:
                    raise ValueError("A cost budget requires a saved control-plane envelope")
                quality_hash = hashlib.sha256(json.dumps(self.quality_settings, sort_keys=True).encode()).hexdigest()
                if self.resume and self.state.get("quality_sha256", quality_hash if not self.quality_settings else None) != quality_hash:
                    raise ValueError("Resume requires the original quality settings")
                self.state["quality_sha256"] = quality_hash
                self.state.pop("budget_stop", None)
                self.evaluation = Evaluation(self.root, self.state["run_id"])
                if self.runtime is not None:
                    runtime = self.runtime
                    if self.envelopes.tasks:
                        runtime = {**runtime, "routes": self.worker_routes, "envelope_routes_version": 1}
                    save_json(self.root / "runtime.json", runtime)
                if self.envelopes.tasks:
                    self.dispatch_journal = DispatchJournal(self.root, self.state)
                    self.state["dispatch_journal_version"] = 1
                    if not self.resume:
                        self.state["candidate_dispatch_version"] = 1
                self.flush_episodes()
                self.memory = Memory(self.memory_path, self.memory_settings)
                self.admit_strict_tasks()
                self.state["status"] = "running"
                if self.resume:
                    self.transition_goal("active", self.next_goal_action(), "run_resumed")
                self.persist()
                active = {}
                heartbeat_sequences = {}
                heartbeat_deadline = None
                try:
                    with self._worker_pool(active) as pool:
                        while True:
                            self._check_deadline()
                            try:
                                self.budget.check()
                            except WorkPaused as error:
                                self.state["budget_stop"] = str(error)
                            merged = {k for k, v in self.state["tasks"].items() if v["status"] == "merged"}
                            failed = {k for k, v in self.state["tasks"].items()
                                      if v["status"] in ("failed", "blocked")}
                            for task in self.plan["tasks"]:
                                if self.state.get("budget_stop"):
                                    break
                                record = self.state["tasks"][task["id"]]
                                if record["status"] != "pending":
                                    continue
                                deps = set(task.get("depends_on", []))
                                if deps & failed:
                                    record.update(status="blocked", error="Dependency failed")
                                    self.stop_record(scope="task", task_id=task["id"],
                                                     attempt=record.get("attempt", 0),
                                                     status="blocked", reason="unknown",
                                                     next_action="inspect_dependencies")
                                    continue
                                if len(active) >= self.max_workers or not deps <= merged:
                                    continue
                                if task["id"] in self.envelopes.tasks:
                                    task = {**task, "paths": list(self.envelopes.tasks[task["id"]]["allowed_paths"])}
                                if not compatible(task, active.values()):
                                    continue
                                self._check_deadline()
                                directory = self.prepare(task)
                                self._check_deadline()
                                key = self.attempt_key(task["id"])
                                sequence = self._previous_heartbeat_sequence(key) if record.get("continued", False) else 0
                                future = pool.submit(self.perform, task, directory)
                                active[future] = task
                                heartbeat_sequences[future] = sequence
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
                                        blocked_record = self.state["tasks"][t["id"]]
                                        blocked_record.update(status="blocked", error="Dependency failed")
                                        self.stop_record(scope="task", task_id=t["id"],
                                                         attempt=blocked_record.get("attempt", 0),
                                                         status="blocked", reason="unknown",
                                                         next_action="inspect_dependencies")
                                break
                            if heartbeat_deadline is None:
                                heartbeat_deadline = monotonic() + _WORKER_HEARTBEAT_INTERVAL
                            while True:
                                try:
                                    remaining = max(0, heartbeat_deadline - monotonic())
                                    if self.deadline is not None:
                                        remaining = min(remaining, max(0, self.deadline - time.monotonic()))
                                    complete, _ = wait(active, timeout=remaining,
                                                       return_when=FIRST_COMPLETED)
                                except KeyboardInterrupt:
                                    self.cancel.set()
                                    raise
                                self._check_deadline()
                                complete.update(future for future in active if future.done())
                                if complete:
                                    break
                                heartbeat_deadline = self._tick_worker_heartbeats(
                                    active, heartbeat_sequences, heartbeat_deadline,
                                )
                            for future in complete:
                                self._publish_worker_heartbeat(self.attempt_key(active[future]["id"]),
                                                               "future_completed",
                                                               heartbeat_sequences.pop(future))
                            for future in complete:
                                task = active.pop(future)
                                try:
                                    self.integrate(task, future.result())
                                except RunDeadlineExpired:
                                    raise
                                except WorkPaused as error:
                                    record = self.state["tasks"][task["id"]]
                                    _, checks = self.attempt_observations.pop(self.attempt_key(task["id"]))
                                    record["_learning_attempt"]["checks"] = checks
                                    record.update(status="paused", error=str(error))
                                    self._save_handoff(task, "worker-paused")
                                    self.task_stop_record(task, "paused", error, "resume_task")
                                    self.transition_goal("paused", f"resume:{task['id']}", "task_paused")
                                    self.event("task_paused", task=task["id"], reason=str(error))
                                    self.persist()
                                except IntegrationBlocked as error:
                                    self.queue_episode(task["id"], "rejected" if error.code == "acceptance_failed"
                                                       else "unknown")
                                    self.state["tasks"][task["id"]].update(
                                        status="failed", error=str(error), blocker_code=error.code)
                                    self.transition_goal("active", "inspect:" + task["id"], "integration_blocked")
                                    self.event("integration_blocked", task=task["id"], status="blocked",
                                               blocker_code=error.code)
                                    self.persist()
                                except Exception as error:
                                    record = self.state["tasks"][task["id"]]
                                    if record["status"] == "merged":
                                        raise
                                    record.update(status="failed", error=str(error))
                                    self._save_handoff(task, "controller-check-failed")
                                    self.queue_episode(task["id"], "unknown" if isinstance(error, DispatchStopped)
                                                       else "rejected")
                                    self.task_stop_record(task, "failed", error, "inspect_task")
                                    self.transition_goal("active", f"inspect:{task['id']}", "task_failed")
                                    self.event("task_failed", task=task["id"], error=str(error))
                                    self.persist()
                                self.flush_episodes()
                            if not active:
                                heartbeat_deadline = None
                            else:
                                heartbeat_deadline = self._tick_worker_heartbeats(
                                    active, heartbeat_sequences, heartbeat_deadline,
                                )
                    if self.state.get("budget_stop"):
                        self.state["status"] = "paused"
                        self.transition_goal("paused", "resume-run", "budget_stopped")
                    elif all(t["status"] == "merged" for t in self.state["tasks"].values()):
                        links = [self.attempt_key(t["id"]) for t in self.plan["tasks"]]
                        checks = []
                        clean = False
                        final_directory = self.state["integration_path"]
                        final_candidate = revision(final_directory)
                        quality_error = None
                        try:
                            assert_project_current(self.repo, self.state["base"], self._plan_paths())
                            for index, argv in enumerate(self.plan["integration_checks"]):
                                checks.append(self.observe_check(
                                    (None, None), "final", index, argv, final_directory,
                                    links=links, expected=final_candidate,
                                ))
                            self.state["quality"] = self.run_quality(
                                (None, None), "final", final_directory, self.state["base"], final_candidate, links=links,
                            )
                            assert_project_current(self.repo, self.state["base"], self._plan_paths())
                        except IntegrationBlocked as error:
                            quality_error = str(error)
                            self.state["blocker_code"] = error.code
                        except WorkPaused as error:
                            self.state["budget_stop"] = str(error)
                        except RevisionChanged as error:
                            checks.append(error.result)
                        except ValueError as error:
                            quality_error = str(error)
                        else:
                            clean = (revision(final_directory) == final_candidate
                                     and not git(final_directory, "status", "--porcelain"))
                        self._check_deadline()
                        self.state["integration_checks"] = checks
                        self.state["status"] = ("paused" if self.state.get("budget_stop") else
                                                "complete" if clean and not quality_error
                                                and all(c["code"] == 0 and not c.get("timeout") for c in checks) else "failed")
                        if quality_error:
                            self.state["error"] = quality_error
                        elif not clean and not self.state.get("budget_stop"):
                            self.state["error"] = "Final checks modified the integration worktree"
                        if self.state["status"] == "failed":
                            failed = next((c for c in checks if c.get("code") != 0), None)
                            reason, error_type = classify_check(failed) if failed else (
                                "unexpected_failure", "check_failure")
                            self.stop_record(scope="run", attempt=None, status="failed", reason=reason,
                                             next_action="inspect_run", error_type=error_type)
                        self.transition_goal("paused" if self.state["status"] == "paused" else
                                             "completed" if self.state["status"] == "complete" else "failed",
                                             "resume-run" if self.state["status"] == "paused" else
                                             "review-run" if self.state["status"] == "complete" else "inspect-run",
                                             "run_finished")
                    else:
                        self.state["status"] = ("paused" if any(t["status"] == "paused"
                                                for t in self.state["tasks"].values()) else "failed")
                        self.transition_goal("paused" if self.state["status"] == "paused" else "failed",
                                             "resume-run" if self.state["status"] == "paused" else "inspect-run",
                                             "run_finished")
                except RunDeadlineExpired:
                    raise
                except BaseException:
                    self.state["status"] = "interrupted"
                    self.stop_record(scope="run", attempt=None, status="interrupted",
                                     reason=("user_pause" if self.cancel.is_set() else "unknown"),
                                     next_action="resume_run", error_type="keyboard_interrupt")
                    self.transition_goal("paused", "resume-run", "run_interrupted")
                    self.persist()
                    raise
                if self.envelopes.tasks:
                    self.state["dispatch_cost"] = self.dispatch_journal.totals()
                self.refresh_scorecard()
                self.persist()
                self.event("run_finished", status=self.state["status"])
                try:
                    learning_root = self.root.parent.parent / "learning"
                    refresh_project_learning(self.root.parent, learning_root, self.repo)
                    self.state["learning_report"] = str(project_learning_dir(learning_root, self.repo) / "REPORT.md")
                except Exception as error:
                    # Learning/reporting is auxiliary: preserve the accepted run result and expose the failure.
                    self.state["learning_error"] = f"{type(error).__name__}: {str(error)[:500]}"
                if self.state["status"] in {"complete", "failed"}:
                    try:
                        self.state["cleanup"] = cleanup_completed_run(self.repo, self.root, self.state)
                    except Exception as error:
                        # Cleanup must never invalidate an accepted run.
                        self.state["cleanup_error"] = f"{type(error).__name__}: {str(error)[:500]}"
                self.persist()
                return self.state
            except RunDeadlineExpired as error:
                return self._deadline_checkpoint(error)
            finally:
                if self.coordination_lease is not None and not self.deadline_workers_unsettled:
                    self._release_coordination("released" if hasattr(self, "state") else "aborted")

    def refresh_scorecard(self):
        events = {}
        for task_id, record in self.state["tasks"].items():
            attempts = []
            for attempt in range(1, record.get("attempt", 0) + 1):
                path = self.root / "evaluation" / task_id / f"{attempt}.json"
                if path.is_file():
                    attempts.append(json.loads(path.read_text(encoding="utf-8")).get("events", []))
            events[task_id] = attempts
        phases = {"fingerprint": self.state.get("fingerprint_seconds", 0.0)}
        phases["queue"] = self.state.get("queue_wait_seconds", 0.0) + self.queue_wait_seconds
        usage = {"prompt_tokens": None, "completion_tokens": None, "total_tokens": None,
                 "cost_usd": None, "coverage": "unknown"}
        rows = getattr(self.dispatch_journal, "rows", [])
        results = [row for row in rows if row.get("kind") == "result"]
        billed = [row for row in results if row.get("usage_complete") is not None]
        if billed and all(row.get("cost_usd") is not None for row in billed):
            usage["cost_usd"] = round(sum(row["cost_usd"] for row in billed), 8)
        token_rows = [row.get("usage", {}) for row in results]
        for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
            if token_rows and all(type(row.get(key)) is int for row in token_rows):
                usage[key] = sum(row[key] for row in token_rows)
        if results and all(row.get("usage_complete") is True for row in results):
            usage["coverage"] = "complete"
        elif results:
            usage["coverage"] = "partial"
        scorecard = build_scorecard(self.state, events, usage=usage)
        scorecard["phase_seconds"].update(phases)
        self.state["scorecard"] = scorecard
        self.state["queue_wait_seconds"] = phases["queue"]

    def admit_strict_tasks(self):
        """Block strict tasks whose requirements are not available on their effective route."""
        if self.plan.get("plan_contract") != "outcomes-v1":
            return
        runtime = self.runtime if isinstance(self.runtime, dict) else {}
        for task in self.plan["tasks"]:
            record = self.state["tasks"][task["id"]]
            if record["status"] != "pending":
                continue
            role = task.get("role", "implementer")
            route = (self.worker_routes.get(role) or runtime.get("routes", {}).get(role)
                     or runtime.get("selected"))
            browser_skill = (isinstance(route, dict) and route.get("backend") == "codex"
                             and "vanguard-fast-browser" in task.get("skills", []))
            report = capability_report(
                route, local_browser=bool(route.get("local_browser", False) or browser_skill)
                if isinstance(route, dict) else False,
            )
            requirements = {name: report["capabilities"][name] for name in task["requires"]}
            unavailable = [name for name, result in requirements.items()
                           if result["status"] != "available"]
            decision = {
                "version": 1,
                "decision": "block" if unavailable else "allow",
                "role": role,
                "backend": route.get("backend") if isinstance(route, dict) else None,
                "requirements": requirements,
                "blockers": unavailable,
            }
            record["capability_admission"] = decision
            if unavailable:
                record.update(status="blocked", error=(
                    "Required capabilities unavailable or unknown on effective route: "
                    + ", ".join(unavailable)))
            self.event("capability_admission", task=task["id"], decision=decision["decision"],
                       blockers=unavailable)
        self.persist()
