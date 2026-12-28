"""Read-only reconciliation of a saved Vanguard run."""

import hashlib
import json
import math
import re
import time
from pathlib import Path

from .app_transactions import AppTransactionJournal
from .contracts import validate
from .control_plane import POLICY_VERSION, ControlPlaneLog, RunEnvelopes, digest, validate_run_envelope
from .dispatch_evidence import (DispatchIdentityMismatch, DispatchStopped, dispatch_totals, read_dispatch_rows,
                                unfinished_dispatches)
from .evaluation import Evaluation, is_link, revision
from .handoffs import HandoffStore
from .process import git
from .sessions import checkpoint_path


def _oid(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", value)


class _Report:
    def __init__(self, root):
        self.root = root
        self.data = dict(version=1, run_id=None, checked_sources=[], findings=[],
                         observed_head=None, expected_head=None, rollback_target=None,
                         decision="safe_to_continue")

    def finding(self, source, status, reason, decision="blocked", **details):
        self.data["findings"].append(dict(source=source, status=status, reason=reason,
                                          decision=decision, **details))
        if decision == "blocked" or self.data["decision"] == "safe_to_continue":
            self.data["decision"] = decision

    def read(self, source, decode):
        self.data["checked_sources"].append(source)
        path = self.root / source
        try:
            if path.is_symlink():
                raise ValueError("Linked artifact")
            return decode(path)
        except FileNotFoundError:
            self.finding(source, "missing", "artifact_missing", "human_review")
        except DispatchIdentityMismatch:
            self.finding(source, "mismatch", "dispatch_identity_mismatch")
        except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
            self.finding(source, "corruption", "artifact_invalid")
        return None

    def object(self, source, validate=lambda obj: obj):
        def decode(path):
            obj = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(obj, dict):
                raise ValueError("Expected JSON object")
            # Reject non-finite numbers and invalid Unicode before comparing digests.
            json.dumps(obj, allow_nan=False, ensure_ascii=False).encode("utf-8")
            return validate(obj)
        return self.read(source, decode)


def _validate_state(state):
    if (not isinstance(state.get("run_id"), str)
            or not re.fullmatch(r"[0-9a-f]{12}", state["run_id"])
            or not _oid(state.get("base")) or not _oid(state.get("integration_head"))
            or not isinstance(state.get("integration_path"), str)
            or not Path(state["integration_path"]).is_absolute()
            or not isinstance(state.get("tasks"), dict)):
        raise ValueError("Invalid run state")
    for tid, task in state["tasks"].items():
        if (not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", tid)
                or not isinstance(task, dict) or type(task.get("attempt")) is not int
                or task["attempt"] < 0 or task.get("status") not in
                ("pending", "running", "paused", "failed", "blocked", "merged")):
            raise ValueError("Invalid task state")
    return state


def _journal(report, source, decode):
    def read(path):
        with path.open("rb") as stream:
            if stream.seek(0, 2):
                stream.seek(-1, 2)
                if stream.read() != b"\n":
                    report.finding(source, "corruption", "journal_truncated")
                    return None
        return decode(path)
    return report.read(source, read)


def _check_plan(report, state, envelope):
    plan = report.object("plan.json", validate)
    if plan is None:
        return None
    fingerprint = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
    if (fingerprint != state.get("plan_hash")
            or {task["id"] for task in plan["tasks"]} != state["tasks"].keys()):
        report.finding("plan.json", "mismatch", "plan_state_mismatch")
    if envelope is not None:
        paths = sorted({path for task in plan["tasks"] for path in task["paths"]})
        spec_hash = hashlib.sha256(plan["spec"].encode("utf-8")).hexdigest()
        risk = (plan.get("risk_review") or {}).get("risk", "unassessed")
        if (paths != envelope["allowed_paths"] or spec_hash != envelope["spec_hash"]
                or envelope["risk_class"] != risk):
            report.finding("run-envelope.json", "mismatch", "run_plan_mismatch")
    return plan


def _routes(report, state):
    source = "runtime.json"
    if not (report.root / source).exists() and not (report.root / source).is_symlink():
        if state.get("envelope_routes_sha256") == digest({}):
            return {}
        report.data["checked_sources"].append(source)
        report.finding(source, "unknown", "routes_unverifiable", "human_review")
        return None
    runtime = report.object(source)
    if runtime is None:
        return None
    routes = runtime.get("routes")
    if runtime.get("envelope_routes_version") != 1 or not isinstance(routes, dict) or any(
            not isinstance(route, dict) for route in routes.values()):
        report.finding(source, "corruption", "route_metadata_invalid")
        return None
    if digest(routes) != state.get("envelope_routes_sha256"):
        report.finding(source, "mismatch", "route_mismatch")
        return None
    return routes


def _check_retry(report, tid, task, limit):
    attempt, status = task["attempt"], task["status"]
    if not attempt:
        return
    if limit is not None and attempt - 1 > limit:
        report.finding("state.json", "mismatch", "retry_budget_exceeded", task_id=tid)
        return
    if status == "merged":
        return
    if status in ("running", "paused") and checkpoint_path(report.root, tid, attempt).is_file():
        return
    if limit is None:
        report.finding("state.json", "unknown", "retry_budget_unknown", "human_review", task_id=tid)
    elif attempt > limit:
        report.finding("state.json", "mismatch", "retry_budget_exhausted", task_id=tid)


def _task_envelopes(value):
    if type(value.get("version")) is not int or value["version"] != 1:
        raise ValueError("Unsupported task envelope version")
    tasks = value["tasks"]
    if not isinstance(tasks, dict):
        raise ValueError("Invalid task envelope collection")
    for envelope in tasks.values():
        limit = envelope["budgets"]["max_retries"]
        if limit is not None and (type(limit) is not int or not 0 <= limit <= 1000):
            raise ValueError("Invalid retry budget")
        if not isinstance(envelope["allowed_tools"], list):
            raise ValueError("Invalid allowed tools")
    return value


def _dispatch_rows(path, state):
    rows = read_dispatch_rows(path, state)
    for row in rows:
        if type(row["policy_version"]) is not int or row["policy_version"] != 1:
            raise ValueError("Unsupported dispatch policy")
        if row["kind"] == "decision":
            if (row["operation"] not in ("worker", "model_metadata", "model_discovery", "model", "tool",
                                         "controller_action")
                    or row["tool"] is not None and not isinstance(row["tool"], str)
                    or row["operation"] == "controller_action" and row["tool"] != "controller.application"
                    or row["reason"] not in ("outside_scope", "cost_budget_reached",
                                             "run_cost_budget_reached", "role_cost_budget_reached",
                                             "risk_or_data_review", "cost_incomplete", "within_policy")):
                raise ValueError("Invalid dispatch operation metadata")
        elif (row["outcome"] not in ("returned", "error") or not isinstance(row["usage"], dict)
              or row["usage"].keys() - {"prompt_tokens", "completion_tokens", "total_tokens"}
              or any(type(count) is not int or not 0 <= count <= 2**53 for count in row["usage"].values())
              or any(row[field] is not None and type(row[field]) is not bool
                     for field in ("usage_complete", "price_reported"))):
            raise ValueError("Invalid dispatch result metadata")
    return rows


def candidate_dispatch(root, state, task_id, attempt, envelope, expected=None):
    """Check the complete covered sequence for this candidate against its saved fingerprint."""
    path = Path(root) / "dispatch.jsonl"
    if not path.is_file():
        raise ValueError("Missing candidate dispatch journal")
    rows = _dispatch_rows(path, state)
    rows = [row for row in rows if row["task_id"] == task_id and row["attempt"] == attempt]
    if unfinished_dispatches(rows):
        raise ValueError("Candidate has unfinished dispatches")
    decisions = {row["correlation_id"]: row for row in rows if row["kind"] == "decision"}
    if not any(row["kind"] == "result" and row["outcome"] == "returned"
               and decisions[row["correlation_id"]]["operation"] == "worker" for row in rows):
        raise ValueError("Candidate has no completed worker dispatch")
    if any(row["kind"] == "decision" and row["decision"] == "allow"
           and row["operation"] == "tool" and row["tool"] not in envelope["allowed_tools"] for row in rows):
        raise ValueError("Candidate dispatch exceeds its scope")
    fingerprint = digest(rows)
    if expected is not None and fingerprint != expected:
        raise ValueError("Candidate dispatch evidence changed")
    return fingerprint


def _check_dispatch(report, state, tasks):
    source = "dispatch.jsonl"
    version = state.get("dispatch_journal_version", 1)
    if type(version) is not int or version != 1:
        report.finding("state.json", "corruption", "dispatch_version_invalid")
    rows = _journal(report, source, lambda path: _dispatch_rows(path, state))
    if rows is None:
        return
    results = {row["correlation_id"]: row["outcome"] for row in rows if row["kind"] == "result"}
    completed_workers = set()
    for row in rows:
        if row["kind"] != "decision" or row["decision"] != "allow":
            continue
        tid, correlation = row["task_id"], row["correlation_id"]
        if results.get(correlation) == "returned" and row["operation"] == "worker":
            completed_workers.add((tid, row["attempt"]))
        if row["billable"] and correlation not in results:
            report.finding(source, "unknown", "billable_decision_unfinished", "human_review",
                           task_id=tid, correlation_id=correlation)
        elif correlation not in results:
            report.finding(source, "unknown", "dispatch_decision_unfinished", "human_review",
                           task_id=tid, correlation_id=correlation)
        if (tid in tasks and row["operation"] == "tool"
                and row["tool"] not in tasks[tid]["allowed_tools"]):
            report.finding(source, "mismatch", "dispatch_scope_mismatch", task_id=tid)
    if any(task["status"] == "merged" and (tid, task["attempt"]) not in completed_workers
           for tid, task in state["tasks"].items()):
        report.finding(source, "missing", "merged_worker_evidence_missing", "human_review")
    if state.get("candidate_dispatch_version") == 1:
        evaluation = Evaluation(report.root, state["run_id"])
        for tid, task in state["tasks"].items():
            if task["status"] != "merged" or tid not in tasks:
                continue
            try:
                anchor = task["dispatch_sha256"]
                if (not isinstance(anchor, str) or not re.fullmatch(r"[0-9a-f]{64}", anchor)
                        or not _oid(task.get("commit"))):
                    raise ValueError("Missing or inconsistent candidate anchor")
                path, manifest = evaluation.read(tid, task["attempt"])
                if path.exists():
                    candidates = [event for event in manifest["events"] if event.get("kind") == "candidate"
                                  and event.get("phase") == "commit" and event.get("status") == "completed"]
                    if (len(candidates) != 1 or candidates[0].get("commit") != task["commit"]
                            or candidates[0].get("dispatch_sha256") != anchor):
                        raise ValueError("Missing or inconsistent candidate anchor")
                candidate_dispatch(report.root, state, tid, task["attempt"], tasks[tid], anchor)
            except (OSError, ValueError, TypeError, KeyError):
                report.finding(source, "mismatch", "candidate_dispatch_mismatch", "human_review", task_id=tid)
    saved_cost = state.get("dispatch_cost")
    if "dispatch_cost" in state and not isinstance(saved_cost, dict):
        report.finding("state.json", "corruption", "dispatch_cost_invalid")
    if isinstance(saved_cost, dict):
        if saved_cost.get("journal_write_failed"):
            report.finding(source, "unknown", "dispatch_journal_write_failed", "human_review")
        totals = dispatch_totals(rows)
        if any(saved_cost.get(key) != totals[key] for key in ("known_calls", "unknown_calls", "known_usd")):
            report.finding(source, "mismatch", "dispatch_totals_mismatch", "human_review")


def _check_p1(report, state, envelope, plan):
    source = "envelope.json"
    markers = {"envelope_sha256", "envelope_routes_sha256", "dispatch_journal_version", "dispatch_cost"}
    if not (markers & state.keys() or any("envelope_sha256" in task for task in state["tasks"].values())
            or any((report.root / name).exists() or (report.root / name).is_symlink()
                   for name in (source, "dispatch.jsonl"))):
        return
    saved = report.object(source, _task_envelopes)
    routes = _routes(report, state)
    tasks = saved["tasks"] if saved is not None else {}
    if saved is not None:
        mismatch = digest(saved) != state.get("envelope_sha256") or tasks.keys() != state["tasks"].keys()
        if routes is not None and plan is not None and envelope is not None:
            expected = RunEnvelopes(report.root, plan, routes, envelope["budgets"]["time_seconds"])
            try:
                mismatch |= digest(saved) != digest(expected.build(state))
            except (ValueError, TypeError, KeyError):
                mismatch = True
        if mismatch:
            report.finding(source, "mismatch", "task_envelope_mismatch")
        for tid, task in state["tasks"].items():
            if tid not in tasks:
                continue
            if ((task["attempt"] or "envelope_sha256" in task)
                    and task.get("envelope_sha256") != digest(tasks[tid])):
                report.finding(source, "mismatch", "task_scope_hash_mismatch", task_id=tid)
            _check_retry(report, tid, task, tasks[tid]["budgets"]["max_retries"])
    _check_dispatch(report, state, tasks)


def _check_git(report, state):
    if state.get("integration_initialized") is False:
        path = report.root / "integration"
        if path.exists() or path.is_symlink():
            report.finding("git:integration", "mismatch", "unrecorded_integration_worktree")
        return
    source = "git:integration"
    report.data["checked_sources"].append(source)
    integration = Path(state["integration_path"])
    try:
        if integration.resolve() != Path(git(integration, "rev-parse", "--show-toplevel")).resolve():
            raise ValueError("Unexpected worktree root")
        head = git(integration, "rev-parse", "--verify", "HEAD")
    except (OSError, RuntimeError, ValueError):
        report.finding(source, "unknown", "integration_unavailable", "human_review")
        return
    report.data["observed_head"] = head
    if head != state["integration_head"]:
        report.finding(source, "mismatch", "integration_head_drift")
    try:
        git(integration, "--no-lazy-fetch", "cat-file", "-e", f"{state['base']}^{{commit}}")
    except (OSError, RuntimeError, ValueError):
        report.finding(source, "unknown", "git_evidence_unavailable", "human_review")


def budget_diagnostic(run_dir):
    """Explain whether a saved run has time budget left; never mutates run state."""
    root = Path(run_dir).resolve()
    state_path, plan_path = root / "state.json", root / "plan.json"
    try:
        for path in (state_path, plan_path):
            if is_link(path.lstat()):
                raise ValueError("linked budget input")
        state = _validate_state(json.loads(state_path.read_text(encoding="utf-8")))
        plan = validate(json.loads(plan_path.read_text(encoding="utf-8")))
        fingerprint = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
        has_budget = "run_budget" in state or (root / "run-budget-contract.json").exists()
        if has_budget and fingerprint != state.get("plan_hash"):
            return {"status": "blocked", "blocker": "run_budget_plan_mismatch",
                    "next_action": "Restore the original reviewed plan before resuming."}
    except (OSError, ValueError, TypeError):
        return {"status": "unknown", "blocker": "run_budget_state_unavailable",
                "next_action": "Inspect state.json and plan.json before resuming."}
    options = plan.get("control_plane", {}) if isinstance(plan, dict) else {}
    seconds = options.get("run_budget_seconds") if isinstance(options, dict) else None
    grace = options.get("cancellation_grace_seconds") if isinstance(options, dict) else None
    path = root / "run-budget-contract.json"
    if not path.exists() and not path.is_symlink():
        if seconds is None and grace is None and "run_budget" not in state:
            return {"status": "legacy", "blocker": None,
                    "next_action": "Legacy run has no whole-run deadline; resume follows legacy policy."}
        return {"status": "blocked", "blocker": "run_budget_contract_missing",
                "next_action": "Reconcile the missing original budget contract; do not resume with a new budget."}
    try:
        if is_link(path.lstat()):
            raise ValueError("linked contract")
        with path.open("rb") as stream:
            data = stream.read(4097)
        if len(data) > 4096:
            raise ValueError("oversized contract")
        contract = json.loads(data)
        budget = contract["budget"]
        ledger = state.get("run_budget", {})
        if (set(contract) != {"run_id", "base", "budget"}
                or contract["run_id"] != state.get("run_id")
                or contract["base"] != state.get("base")
                or not isinstance(budget, dict) or budget.get("version") != 1
                or budget.get("run_budget_seconds") != seconds
                or budget.get("cancellation_grace_seconds") != (5 if grace is None else grace)
                or budget.get("expires_at") != ledger.get("expires_at")
                or (seconds is not None and ledger.get("run_budget_seconds") != seconds)):
            raise ValueError("contract/state/plan mismatch")
        expiry = budget.get("expires_at")
        if expiry is not None and (type(expiry) not in (int, float) or not 0 <= expiry <= 10_000_000_000):
            raise ValueError("invalid expiry")
        remaining = ledger.get("remaining_seconds")
        if seconds is not None and (type(remaining) not in (int, float) or not math.isfinite(remaining)
                                    or not 0 <= remaining <= seconds):
            raise ValueError("invalid remaining budget")
        now = time.time()
        last_wall = ledger.get("last_wall_time", 0)
        if type(last_wall) not in (int, float) or not math.isfinite(last_wall):
            raise ValueError("invalid budget checkpoint time")
        if ledger.get("blocker") == "clock_moved_backwards" or last_wall > now:
            return {"status": "blocked", "blocker": "clock_moved_backwards",
                    "expires_at": expiry,
                    "next_action": "Reconcile the clock anomaly before starting another worker."}
        if seconds is not None and remaining <= 0:
            return {"status": "blocked", "blocker": "run_budget_expired", "expires_at": expiry,
                    "next_action": "Start a newly reviewed run to obtain a new time budget."}
        if expiry is not None and (expiry <= now or ledger.get("blocker") == "Run deadline expired"):
            return {"status": "blocked", "blocker": "run_budget_expired", "expires_at": expiry,
                    "next_action": "Start a newly reviewed run to obtain a new time budget."}
        if ledger.get("blocker"):
            raise ValueError("unrecognized budget blocker")
        return {"status": "available", "blocker": None, "expires_at": expiry,
                "remaining_seconds": min(remaining, expiry - now) if expiry is not None else None}
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return {"status": "blocked", "blocker": "run_budget_contract_invalid",
                "next_action": "Reconcile the original run budget contract; do not reset its expiry."}


def app_operation_blocker(run_dir):
    """A journal owned by the run must be reconciled before resuming execution."""
    root = Path(run_dir).resolve()
    for path in (root / "app-transactions.json", root / ".vanguard" / "app-transactions.json"):
        try:
            if not path.parent.exists():
                continue
            if is_link(path.parent.lstat()):
                raise ValueError("linked app journal directory")
            if not path.exists() and not path.is_symlink():
                continue
            if is_link(path.lstat()):
                raise ValueError("linked app journal")
            transactions = AppTransactionJournal(path)._read()["transactions"]
            if any(row["status"] in {"planned", "unknown"} for row in transactions):
                return {"blocker": "app_operation_requires_reconcile",
                        "next_action": "Reconcile the app configuration operation before resuming."}
        except (OSError, ValueError, TypeError, KeyError):
            return {"blocker": "app_journal_invalid",
                    "next_action": "Inspect the run's app configuration journal before resuming."}
    return None


def resume_blocker(run_dir):
    budget = budget_diagnostic(run_dir)
    if budget["status"] == "blocked":
        return {"run_budget_status": budget, "blocker": budget["blocker"], "next_action": budget["next_action"]}
    return app_operation_blocker(run_dir) or dispatch_resume_blocker(run_dir)


def dispatch_resume_blocker(run_dir):
    """Keep unknown effects blocked until their journal has been reconciled."""
    root = Path(run_dir).resolve()
    path = root / "dispatch.jsonl"
    try:
        if not path.exists() and not path.is_symlink():
            return None
        state = json.loads((root / "state.json").read_text(encoding="utf-8"))
        rows = _dispatch_rows(path, state)
        if unfinished_dispatches(rows):
            return {"blocker": "dispatch_requires_reconcile",
                    "diagnostic": "Unfinished dispatches require reconciliation before resuming.",
                    "next_action": "Inspect unfinished actions and reconcile their effects before resuming."}
    except (OSError, ValueError, TypeError, KeyError) as error:
        return {"blocker": "dispatch_journal_invalid",
                "diagnostic": str(error) if isinstance(error, DispatchStopped) else "Dispatch journal is invalid.",
                "next_action": "Inspect the dispatch journal and run identity before resuming."}
    return None


def handoff_summary(run_dir, state):
    """Expose saved semantic handoff fields without claiming native session continuity."""
    root = Path(run_dir).resolve()
    if not any(task.get("handoff") for task in state.get("tasks", {}).values()):
        return []
    try:
        plan_path = root / "plan.json"
        if is_link(plan_path.lstat()):
            return []
        plan = validate(json.loads(plan_path.read_text(encoding="utf-8")))
        if hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest() != state.get("plan_hash"):
            return []
        integration = root / "integration"
        merged = any(task.get("status") == "merged" for task in state["tasks"].values())
        if merged and (is_link(integration.lstat()) or Path(state["integration_path"]).resolve() != integration):
            return []
        goal = plan["goal"]
        identity = {"current_spec": plan["spec"],
                    "current_goal_sha256": digest({key: goal[key] for key in ("objective", "success_criteria")}),
                    "current_revision": revision(integration) if merged else None}
        store = HandoffStore(root, state["run_id"])
    except (OSError, RuntimeError, ValueError, TypeError, KeyError):
        return []
    rows = []
    for task_id, task in state.get("tasks", {}).items():
        reference = task.get("handoff")
        match = re.fullmatch(r"handoffs/[a-z][a-z0-9-]{0,39}/([1-9][0-9]*)\.json", reference or "")
        if not match:
            continue
        try:
            if reference != f"handoffs/{task_id}/{match.group(1)}.json":
                continue
            handoff = store.read(task_id, int(match.group(1)), **identity)
            if not handoff or handoff["stale"]:
                continue
            rows.append({"task_id": task_id, "path": reference,
                         "criteria": handoff.get("criteria", []),
                         "verified_revision": handoff.get("verified_revision"),
                         "changed_artifacts": handoff.get("changed_artifacts", []),
                         "blockers": handoff.get("blockers", []),
                         "next_action": handoff.get("next_action"),
                         "continuation_kind": handoff.get("continuation_kind"),
                         "session_continuity": (
                             "native_session" if handoff.get("continuation_kind") == "native_session"
                             else "not_native_session")})
        except (OSError, ValueError, TypeError, KeyError):
            continue
    return rows


def reconcile(run_dir):
    """Return a JSON-serializable report for the supplied run directory."""
    report = _Report(Path(run_dir).resolve())
    from .action_recovery import application_action_blocker

    if action := application_action_blocker(report.root / "application-actions"):
        report.finding("application-actions", "unknown", action["blocker"], action["next_action"])
    state = report.object("state.json", _validate_state)
    budget = budget_diagnostic(report.root)
    report.data["run_budget"] = budget
    if budget["status"] == "blocked":
        report.finding("run-budget-contract.json", "mismatch", budget["blocker"],
                       next_action=budget.get("next_action"))
    if app := app_operation_blocker(report.root):
        report.finding("app-transactions.json", "unknown", app["blocker"], next_action=app["next_action"])
    envelope = report.object("run-envelope.json", validate_run_envelope)
    records = _journal(report, "control-plane.jsonl", lambda path: ControlPlaneLog(path).records())
    if envelope is not None:
        report.data.update(run_id=envelope["run_id"], rollback_target=envelope["rollback_target"])
    if records is not None:
        if not records:
            report.finding("control-plane.jsonl", "missing", "logged_envelope_missing", "human_review")
        elif envelope is not None and records[0] != envelope:
            report.finding("control-plane.jsonl", "mismatch", "logged_envelope_mismatch")
        if envelope is not None and any(row["run_id"] != envelope["run_id"] for row in records):
            report.finding("control-plane.jsonl", "mismatch", "logged_run_mismatch")
    if state is not None:
        report.data.update(run_id=state["run_id"], expected_head=state["integration_head"])
        if envelope is not None and (envelope["run_id"] != state["run_id"]
                                     or envelope["rollback_target"] != state["base"]):
            report.finding("run-envelope.json", "mismatch", "run_identity_or_rollback_mismatch")
        if envelope is not None and (
            envelope["goal_ref"] != f"goal:{state['run_id']}"
            or envelope["task_id"] != "run"
            or envelope["allowed_tools"] != ["controller.git", "worker"]
            or envelope["policy_version"] != POLICY_VERSION
            or envelope["data_class"] != "unknown"
        ):
            report.finding("run-envelope.json", "mismatch", "run_contract_mismatch")
        _check_git(report, state)
        plan = _check_plan(report, state, envelope)
        _check_p1(report, state, envelope, plan)
    return report.data
