"""Validate untrusted model output before creating any process or worktree."""

import json
import os
import re
from pathlib import Path, PurePosixPath

from .test_selection import FULL, LINT


PLAN_SCHEMA = 1


class ContractError(ValueError):
    pass


class RouteError(ContractError):
    pass


def safe_relative(value):
    if not isinstance(value, str) or not value or "\\" in value or ":" in value:
        raise ContractError(f"Expected a relative POSIX path: {value!r}")
    p = PurePosixPath(value)
    if p.is_absolute() or ".." in p.parts or any(x.rstrip(" .").casefold() == ".git" for x in p.parts):
        raise ContractError(f"Unsafe path: {value!r}")
    if str(p) == "." or any(x in value for x in "*?[]\x00\n\r"):
        raise ContractError(f"Use a literal file or directory prefix: {value!r}")
    return value


def owns(path, prefixes):
    def canonical(value):
        value = str(PurePosixPath(value))
        return value.casefold() if os.name == "nt" else value

    path = canonical(path)
    return any(path == canonical(p) or (p.endswith("/") and path.startswith(canonical(p) + "/"))
               for p in prefixes)


def overlap(left, right):
    return any(owns(a.rstrip("/"), [b]) or owns(b.rstrip("/"), [a]) for a in left for b in right)


def commands(value, label):
    if not isinstance(value, list) or not value:
        raise ContractError(f"{label} must contain at least one argv array")
    for argv in value:
        if not isinstance(argv, list) or not argv or any(not isinstance(a, str) or not a or "\x00" in a for a in argv):
            raise ContractError(f"{label}: commands must be nonempty argv arrays, never shell strings")


def validate_risk_review(risk, label):
    if not isinstance(risk, dict) or risk.get("risk") not in ("low", "moderate", "high", "unassessed"):
        raise ContractError(f"{label} must declare low, moderate, high or unassessed risk")
    if type(risk.get("human_gate_required")) is not bool:
        raise ContractError(f"{label} must declare human_gate_required as a boolean")
    for field in ("threats", "controls"):
        values = risk.get(field, [])
        if (not isinstance(values, list) or len(values) > 20
                or any(not isinstance(value, str) or not value.strip() or len(value) > 1000 for value in values)):
            raise ContractError(f"{label}.{field} must be a list of short text items")


def task_risk_tier(plan, task):
    order = {"low": 0, "moderate": 1, "high": 2, "unassessed": 3}
    overall = (plan.get("risk_review") or {}).get("risk", "unassessed")
    individual = (task.get("risk_review") or {}).get("risk", overall)
    return max((overall, individual), key=lambda risk: order.get(risk, 3))
def validate_classification(task):
    route = task["classification"]
    label = f"{task['id']}.classification"
    if not isinstance(route, dict):
        raise ContractError(f"{label} must be an object")
    for field, limit in (("intent", 100), ("domain", 100), ("rationale", 500)):
        value = route.get(field)
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ContractError(f"{label}.{field} must be bounded non-empty text")
    confidence = route.get("confidence")
    if type(confidence) not in (int, float) or not 0 <= confidence <= 1:
        raise ContractError(f"{label}.confidence must be a finite number from 0 to 1")
    for field, pattern in (("tools", r"[a-z][a-z0-9_]{0,63}"),
                           ("unavailable", r"[a-z0-9][a-z0-9_:-]{0,99}")):
        values = route.get(field)
        if (not isinstance(values, list) or len(values) > 32
                or any(not isinstance(value, str) or not re.fullmatch(pattern, value) for value in values)
                or len(set(values)) != len(values)):
            raise ContractError(f"{label}.{field} must be a bounded list of unique capability names")


_CAPABILITIES = {"files", "terminal", "local_browser", "vision", "native_ui", "app_config"}


def _validate_outcomes_task(task, task_id):
    requires = task.get("requires")
    if (not isinstance(requires, list) or not requires
            or any(not isinstance(value, str) or value not in _CAPABILITIES for value in requires)
            or len(set(requires)) != len(requires)):
        raise ContractError(f"{task_id}.requires must list unique known capabilities")

    outcomes = task.get("outcomes")
    if not isinstance(outcomes, list) or not outcomes:
        raise ContractError(f"{task_id}.outcomes must contain at least one outcome")
    outcome_ids = set()
    for outcome in outcomes:
        if not isinstance(outcome, dict):
            raise ContractError(f"{task_id}.outcomes entries must be objects")
        outcome_id = outcome.get("id")
        if (not isinstance(outcome_id, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", outcome_id)
                or outcome_id in outcome_ids):
            raise ContractError(f"{task_id}: invalid or duplicate outcome id")
        if (not isinstance(outcome.get("criterion"), str) or not outcome["criterion"].strip()
                or len(outcome["criterion"]) > 1000 or type(outcome.get("required")) is not bool):
            raise ContractError(f"{task_id}.{outcome_id}: criterion and required boolean are required")
        outcome_ids.add(outcome_id)

    verification = task.get("verification")
    if not isinstance(verification, list):
        raise ContractError(f"{task_id}.verification must be a list")
    verified = set()
    for binding in verification:
        if not isinstance(binding, dict):
            raise ContractError(f"{task_id}.verification entries must be objects")
        outcome_id, check_index = binding.get("outcome_id"), binding.get("check_index")
        if (not isinstance(outcome_id, str) or outcome_id not in outcome_ids
                or type(check_index) is not int or not 0 <= check_index < len(task["checks"])):
            raise ContractError(f"{task_id}.verification must reference an outcome and existing check")
        verified.add(outcome_id)
    missing = {o["id"] for o in outcomes if o["required"]} - verified
    if missing:
        raise ContractError(f"{task_id}: required outcomes lack verification: {sorted(missing)}")

    budget = task.get("execution_budget")
    if not isinstance(budget, dict):
        raise ContractError(f"{task_id}.execution_budget is required")
    worker_seconds, attempts = budget.get("worker_seconds"), budget.get("max_new_attempts")
    if type(worker_seconds) is not int or not 1 <= worker_seconds <= 3600:
        raise ContractError(f"{task_id}.execution_budget.worker_seconds must be 1..3600")
    if type(attempts) is not int or not 1 <= attempts <= 5:
        raise ContractError(f"{task_id}.execution_budget.max_new_attempts must be 1..5")

    paths = task["paths"]
    if len(paths) > 6 or any(path.endswith("/") for path in paths):
        raise ContractError(f"{task_id}.paths must contain at most six literal files; directory prefixes need rationale")


def validate(plan):
    if not isinstance(plan, dict) or plan.get("version") != PLAN_SCHEMA:
        raise ContractError(f"Expected plan version {PLAN_SCHEMA}")
    if not isinstance(plan.get("name"), str) or not plan["name"].strip():
        raise ContractError("Plan name is required")
    if not isinstance(plan.get("spec"), str) or not plan["spec"].strip():
        raise ContractError("Write a spec with observable acceptance criteria first")
    if type(plan.get("max_workers", 1)) is not int or not 1 <= plan.get("max_workers", 1) <= 8:
        raise ContractError("Plan max_workers must be 1..8")
    plan_contract = plan.get("plan_contract")
    if plan_contract not in (None, "outcomes-v1"):
        raise ContractError(f"Unknown plan_contract: {plan_contract!r}")
    strict_outcomes = plan_contract == "outcomes-v1"
    goal = plan.get("goal")
    if goal is not None:
        if not isinstance(goal, dict):
            raise ContractError("goal must be an object")
        if (not isinstance(goal.get("objective"), str) or not goal["objective"].strip()
                or len(goal["objective"]) > 4000):
            raise ContractError("goal.objective must be bounded non-empty text")
        criteria = goal.get("success_criteria")
        if (not isinstance(criteria, list) or not 1 <= len(criteria) <= 20
                or any(not isinstance(value, str) or not value.strip() or len(value) > 1000 for value in criteria)):
            raise ContractError("goal.success_criteria must contain 1..20 short text items")
        if goal.get("status") not in ("active", "paused", "completed", "failed"):
            raise ContractError("goal.status must be active, paused, completed or failed")
        if not isinstance(goal.get("next_action"), str) or not goal["next_action"].strip():
            raise ContractError("goal.next_action is required")
        if goal.get("source") not in ("user-request", "planner", "human-review"):
            raise ContractError("goal.source must identify its authority")
    prototype = plan.get("prototype")
    if prototype is not None:
        if not isinstance(prototype, dict) or type(prototype.get("needed")) is not bool:
            raise ContractError("prototype must state whether a prototype is needed")
        if any(not isinstance(prototype.get(key, ""), str) for key in ("artifact", "reason")):
            raise ContractError("prototype artifact and reason must be text")
    revision = plan.get("revision")
    if revision is not None:
        if (not isinstance(revision, dict) or revision.get("version") != 1
                or not isinstance(revision.get("parent_sha256"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", revision["parent_sha256"])
                or not isinstance(revision.get("reason"), str)
                or not 1 <= len(revision["reason"].strip()) <= 2000
                or not isinstance(revision.get("evidence"), list)
                or not 1 <= len(revision["evidence"]) <= 20
                or any(not isinstance(item, str) or not item.strip() or len(item) > 500
                       for item in revision["evidence"])):
            raise ContractError("Invalid plan revision history")
    risk = plan.get("risk_review")
    if risk is not None:
        validate_risk_review(risk, "risk_review")
    tasks = plan.get("tasks")
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= 32:
        raise ContractError("Expected 1..32 tasks; split larger work into milestones")
    ids = set()
    for t in tasks:
        if not isinstance(t, dict):
            raise ContractError("Task must be an object")
        tid = t.get("id", "")
        if not isinstance(tid, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", tid) or tid in ids:
            raise ContractError(f"Invalid or duplicate task id: {tid!r}")
        ids.add(tid)
        if "risk_review" in t:
            validate_risk_review(t["risk_review"], f"{tid}.risk_review")
            review = t["risk_review"]
            if (review["risk"] in ("high", "unassessed") or review["human_gate_required"]) and not review.get("threats"):
                raise ContractError(f"{tid}: explain the risk requiring human review in threats")
        if t.get("role", "implementer") not in ("implementer", "reviewer", "researcher"):
            raise ContractError(f"{tid}: unknown worker role")
        if type(t.get("web_search", False)) is not bool:
            raise ContractError(f"{tid}: web_search must be a boolean")
        for key in ("title", "prompt"):
            if not isinstance(t.get(key), str) or not t[key].strip():
                raise ContractError(f"{tid}: missing {key}")
        if not isinstance(t.get("paths"), list) or not t["paths"]:
            raise ContractError(f"{tid}: declare exclusive writable paths")
        for p in t["paths"]:
            safe_relative(p)
        deps = t.get("depends_on", [])
        if not isinstance(deps, list) or any(not isinstance(d, str) for d in deps):
            raise ContractError(f"{tid}: depends_on must be a list of ids")
        if not isinstance(t.get("skills", []), list) or any(
            not isinstance(s, str) or not re.fullmatch(r"[a-z0-9-]+", s) for s in t.get("skills", [])
        ):
            raise ContractError(f"{tid}: invalid skill names")
        if "classification" in t:
            validate_classification(t)
        commands(t.get("checks"), f"{tid}.checks")
        resources = t.get("exclusive_resources", [])
        if not isinstance(resources, list) or any(
                not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", name)
                for name in resources):
            raise ContractError("exclusive_resources requires lowercase resource names")
        selectable = t.get("selectable_checks", [])
        if (not isinstance(selectable, list)
                or any(type(i) is not int or not 0 <= i < len(t["checks"]) or t["checks"][i] != FULL
                       for i in selectable) or (selectable and (strict_outcomes or "red" in t))):
            raise ContractError("selectable_checks requires plain pytest checks without RED or strict outcomes")
        deduplicable_checks = t.get("deduplicable_checks", [])
        if (not isinstance(deduplicable_checks, list)
                or any(type(index) is not int or not 0 <= index < len(t["checks"])
                       for index in deduplicable_checks)
                or len(set(deduplicable_checks)) != len(deduplicable_checks)):
            raise ContractError(f"{tid}.deduplicable_checks must contain unique valid check indices")
        if strict_outcomes:
            _validate_outcomes_task(t, tid)
        if "red" in t:
            r = t["red"]
            if (not isinstance(r, dict) or type(r.get("check")) is not int
                    or not 0 <= r["check"] < len(t["checks"])
                    or not isinstance(r.get("contains"), str) or not r["contains"].strip()):
                raise ContractError(f"{tid}: red needs a check index and expected failure text")
    if plan.get("spec_routing") is not None:
        from .knowledge import validate_routing

        try:
            validate_routing(plan["spec"], plan["spec_routing"], ids)
        except ValueError as error:
            raise ContractError(f"Invalid spec_routing: {error}") from error
    for t in tasks:
        if any(d not in ids or d == t["id"] for d in t.get("depends_on", [])):
            raise ContractError(f"{t['id']}: unknown dependency or self-dependency")
    done = set()
    while len(done) != len(tasks):
        ready = {t["id"] for t in tasks if t["id"] not in done and set(t.get("depends_on", [])) <= done}
        if not ready:
            raise ContractError("Dependency cycle")
        done.update(ready)
    commands(plan.get("integration_checks"), "integration_checks")
    if any(task.get("selectable_checks") for task in tasks):
        if FULL not in plan["integration_checks"] or LINT not in plan["integration_checks"]:
            raise ContractError("Full pytest and Ruff required for final acceptance")
        deps = plan.get("test_dependencies", {})
        if not isinstance(deps, dict) or any(
                not isinstance(values, list) or not all(isinstance(v, str) for v in values)
                for values in deps.values()):
            raise ContractError("test_dependencies must map source paths to test lists")
    if any(task.get("deduplicable_checks") for task in tasks):
        value = plan.get("check_oracle_version")
        if not isinstance(value, str) or not value.strip() or len(value) > 256:
            raise ContractError("check_oracle_version is required and must be a non-empty value <= 256 chars")
        pin = plan.get("check_toolchain_fingerprint")
        if pin is not None and (not isinstance(pin, str) or not pin.strip() or len(pin) > 256):
            raise ContractError("check_toolchain_fingerprint must be a non-empty expected pin <= 256 chars")
    if "goal" not in plan:
        plan["goal"] = {"objective": plan["name"], "success_criteria": [plan["spec"][:1000]],
                         "status": "active", "next_action": tasks[0]["id"], "source": "planner"}
    return plan


def load(path):
    return validate(json.loads(Path(path).read_text(encoding="utf-8-sig")))
