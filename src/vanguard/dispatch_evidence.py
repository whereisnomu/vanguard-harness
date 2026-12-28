"""Append-only policy decisions, dispatch outcomes and observed spend."""

import json
import os
import time
from decimal import Decimal
from pathlib import Path
from threading import Lock


class DispatchStopped(ValueError):
    """The covered action did not receive a durable allow decision."""


class DispatchIdentityMismatch(DispatchStopped):
    """A dispatch row contradicts the identity or scope in the saved state."""


def read_dispatch_rows(path, state):
    if path.is_symlink():
        raise DispatchStopped("Invalid dispatch journal path")
    if not path.exists():
        return []
    try:
        with path.open(encoding="utf-8") as journal:
            rows = []
            open_decisions = {}
            for line in journal:
                if not line.endswith("\n"):
                    raise ValueError("Incomplete dispatch record")
                row = json.loads(line)
                identity = tuple(row[key] for key in (
                    "version", "run_id", "task_id", "attempt", "policy_version", "scope"))
                correlation = row["correlation_id"]
                if row["version"] != 1:
                    raise ValueError("Unsupported dispatch record version")
                task = state["tasks"].get(row["task_id"])
                if type(row["attempt"]) is not int or row["attempt"] < 1:
                    raise ValueError("Invalid dispatch attempt")
                if (task is None or row["run_id"] != state["run_id"]
                        or row["scope"]["envelope_sha256"] != task.get("envelope_sha256")
                        or row["attempt"] > task["attempt"]):
                    raise DispatchIdentityMismatch("Dispatch identity does not match run state")
                if row["kind"] == "decision":
                    if (correlation != f"{row['run_id']}:{len(rows) + 1}"
                            or row["decision"] not in ("allow", "deny", "review_required")
                            or type(row["billable"]) is not bool):
                        raise ValueError("Invalid dispatch decision")
                    if row["decision"] == "allow":
                        open_decisions[correlation] = identity
                elif row["kind"] == "result":
                    if open_decisions.pop(correlation, None) != identity:
                        raise ValueError("Result without matching allow decision")
                    cost = row["cost_usd"]
                    if cost is not None and (type(cost) not in (int, float) or not 0 <= cost <= 1_000_000_000):
                        raise ValueError("Invalid recorded cost")
                else:
                    raise ValueError("Unknown dispatch record kind")
                rows.append(row)
            return rows
    except DispatchIdentityMismatch:
        raise
    except (OSError, ValueError, TypeError, KeyError) as error:
        raise DispatchStopped("Dispatch journal cannot be read") from error


def dispatch_totals(rows, task_id=None):
    pending = {}
    known = []
    for row in rows:
        if task_id is not None and row["task_id"] != task_id:
            continue
        if row["kind"] == "decision" and row["decision"] == "allow" and row["billable"]:
            pending[row["correlation_id"]] = True
        elif row["kind"] == "result" and row["correlation_id"] in pending:
            if row["cost_usd"] is not None:
                known.append(row["cost_usd"])
                del pending[row["correlation_id"]]
    return {"known_usd": float(sum(Decimal(str(value)) for value in known)) if known else None,
            "known_calls": len(known),
            "unknown_calls": len(pending), "complete": not pending}


def unfinished_dispatches(rows):
    """Return allowed decisions whose results were never durably recorded."""
    pending = {}
    for row in rows:
        if row["kind"] == "decision" and row["decision"] == "allow":
            pending[row["correlation_id"]] = row
        elif row["kind"] == "result":
            pending.pop(row["correlation_id"], None)
    return list(pending.values())


def cost_report(root, state):
    path = Path(root) / "dispatch.jsonl"
    if not path.is_file():
        raise DispatchStopped("Missing dispatch journal")
    totals = dispatch_totals(read_dispatch_rows(path, state))
    failed = state.get("dispatch_cost", {}).get("journal_write_failed", False)
    return {**totals, "complete": totals["complete"] and not failed, "journal_write_failed": failed}


class DispatchJournal:
    def __init__(self, root, state):
        self.path = root / "dispatch.jsonl"
        self.lock = Lock()
        version = state.get("dispatch_journal_version")
        if version is not None and (version != 1 or not self.path.is_file()):
            raise DispatchStopped("Missing or unsupported dispatch journal")
        self.rows = read_dispatch_rows(self.path, state)
        if not self.path.exists():
            with self.path.open("xb") as journal:
                os.fsync(journal.fileno())
        self.broken = False

    def totals(self):
        totals = dispatch_totals(self.rows)
        return {**totals, "complete": totals["complete"] and not self.broken,
                "journal_write_failed": self.broken}

    def append(self, row):
        if self.broken:
            raise DispatchStopped("Dispatch journal unavailable")
        try:
            if self.path.is_symlink() or not self.path.is_file():
                raise OSError("Missing or linked journal")
            with self.path.open("a", encoding="utf-8") as journal:
                journal.write(json.dumps(row, allow_nan=False) + "\n")
                journal.flush()
                os.fsync(journal.fileno())
        except OSError as error:
            self.broken = True
            raise DispatchStopped("Dispatch journal write failed") from error
        self.rows.append(row)


class TaskDispatch:
    def __init__(self, journal, envelope, envelope_sha256, attempt, human_gate, run_cost_limit=None,
                 role_cost_limit=None, role_task_ids=None, *, observable_tools=()):
        self.observable_tools = observable_tools
        self.journal = journal
        self.envelope = envelope
        self.human_gate = human_gate
        self.run_cost_limit = run_cost_limit
        self.role_cost_limit = role_cost_limit
        self.role_task_ids = frozenset(role_task_ids or ())
        if role_cost_limit is not None and envelope["task_id"] not in self.role_task_ids:
            raise ValueError("Role cost budget requires the current task in its scope")
        self.identity = {"version": 1, "run_id": envelope["run_id"], "task_id": envelope["task_id"],
                         "attempt": attempt, "policy_version": envelope["policy_version"],
                         "scope": {"envelope_sha256": envelope_sha256}}

    def begin(self, operation, *, tool=None, scope_ok=True, billable=False):
        allowed_tools = self.envelope["allowed_tools"]
        allowed_tool = tool in allowed_tools
        with self.journal.lock:
            totals = dispatch_totals(self.journal.rows, self.envelope["task_id"]) if billable else None
            run_totals = dispatch_totals(self.journal.rows) if billable and self.run_cost_limit is not None else None
            role_totals = (dispatch_totals([row for row in self.journal.rows
                                           if row["task_id"] in self.role_task_ids])
                           if billable and self.role_cost_limit is not None else None)
            limit = self.envelope["budgets"]["max_cost"]
            if not scope_ok or (operation == "tool" and not allowed_tool):
                decision, reason = "deny", "outside_scope"
            elif run_totals is not None and (not run_totals["complete"]
                    or (run_totals["known_usd"] or 0) >= self.run_cost_limit):
                decision, reason = "deny", "run_cost_budget_reached"
            elif role_totals is not None and (not role_totals["complete"]
                    or (role_totals["known_usd"] or 0) >= self.role_cost_limit):
                decision, reason = "deny", "role_cost_budget_reached"
            elif billable and limit is not None and (totals["known_usd"] or 0) >= limit:
                decision, reason = "deny", "cost_budget_reached"
            elif (self.human_gate or self.envelope["risk_tier"] == "high"
                  or self.envelope["data_class"] in ("confidential", "restricted")):
                decision, reason = "review_required", "risk_or_data_review"
            elif billable and limit is not None and not totals["complete"]:
                decision, reason = "review_required", "cost_incomplete"
            else:
                decision, reason = "allow", "within_policy"
            correlation = f"{self.envelope['run_id']}:{len(self.journal.rows) + 1}"
            self.journal.append({**self.identity, "kind": "decision", "correlation_id": correlation,
                                 "time_unix_nano": time.time_ns(),
                                 "operation": operation, "tool": tool if allowed_tool or tool in self.observable_tools
                                 or (operation == "controller_action" and tool == "controller.application") else None,
                                 "decision": decision, "reason": reason, "billable": billable})
        if decision != "allow":
            if reason in ("run_cost_budget_reached", "role_cost_budget_reached"):
                from .sessions import WorkPaused

                scope = "Role" if reason == "role_cost_budget_reached" else "Run"
                raise WorkPaused(f"{scope} cost budget exhausted or prior cost is unknown")
            raise DispatchStopped(f"Dispatch {decision}: {reason} ({correlation})")
        return correlation

    def finish(self, correlation, outcome, usage=None, *, billable=False):
        from .provenance import model_metadata

        usage = usage if isinstance(usage, dict) else {}
        counters = {key: usage[key] for key in ("prompt_tokens", "completion_tokens", "total_tokens")
                    if type(usage.get(key)) is int and 0 <= usage[key] <= 2**53}
        observed_usage = ("total_tokens" in counters
                          or {"prompt_tokens", "completion_tokens"} <= counters.keys())
        price = usage.get("cost_usd")
        observed_price = type(price) in (int, float) and 0 <= price <= 1_000_000_000
        known = billable and observed_usage and observed_price
        metadata = model_metadata(usage.get("model_metadata")) if billable else {}
        with self.journal.lock:
            self.journal.append({**self.identity, "kind": "result", "correlation_id": correlation,
                                 "time_unix_nano": time.time_ns(),
                                 "outcome": outcome, "usage": counters,
                                 "usage_complete": observed_usage if billable else None,
                                 "price_reported": observed_price if billable else None,
                                 "cost_usd": price if known else None,
                                 **({"model_metadata": metadata} if metadata else {})})

    def invoke(self, operation, dispatch, *, billable=False, model_usage=False):
        correlation = self.begin(operation, billable=billable)
        try:
            result = dispatch()
        except BaseException:
            if not self.journal.broken:
                self.finish(correlation, "error", billable=billable)
            raise
        self.finish(correlation, "returned", result[1] if model_usage else None, billable=billable)
        return result
