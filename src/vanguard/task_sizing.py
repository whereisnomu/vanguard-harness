"""Size fresh Codex proposals before approval. Never transform a loaded plan."""
from collections import defaultdict

from .contracts import task_risk_tier, validate

_FIELDS = {"id", "title", "prompt", "role", "depends_on", "paths", "skills",
           "classification", "checks", "small_feature", "risk_review", "web_search"}


def _boundary(plan, group, children):
    if any(key in plan for key in ("spec_routing", "plan_contract", "revision")):
        return "explicit plan contract"
    if not 2 <= len(group) <= 4:
        return "feature size"
    first = group[0]
    for task in group:
        if task.keys() - _FIELDS or task.get("role", "implementer") != "implementer":
            return "role or explicit checkpoint"
        if (task_risk_tier(plan, task) != "low"
                or plan["risk_review"]["human_gate_required"]
                or task.get("risk_review", {}).get("human_gate_required")
                or task.get("risk_review") != first.get("risk_review")):
            return "risk review"
        if (set(task["paths"]) != set(first["paths"])
                or task.get("skills", []) != first.get("skills", [])
                or task.get("web_search", False) != first.get("web_search", False)):
            return "different access"
        route = task["classification"]
        if route["intent"] != "implement" or any(
            route.get(k) != first["classification"].get(k)
            for k in ("domain", "tools", "unavailable")
        ):
            return "different route"
    for parent, child in zip(group, group[1:]):
        if (children[parent["id"]] != [child["id"]]
                or child.get("depends_on") != [parent["id"]]):
            return "independent or branching dependency"
    return None


def size_proposal(plan):
    tasks = plan["tasks"]
    groups = defaultdict(list)
    children = defaultdict(list)
    decisions = []
    for task in tasks:
        feature = task.get("small_feature")
        if isinstance(feature, str) and feature.strip() and len(feature) <= 64:
            groups[feature].append(task)
        else:
            decisions.append(dict(ids=[task["id"]], reason="no shared feature declared"))
        for dep in task.get("depends_on", []):
            children[dep].append(task["id"])

    aliases = {}
    for group in groups.values():
        reason = _boundary(plan, group, children)
        ids = [t["id"] for t in group]
        decisions.append(dict(ids=ids, reason=reason or "linear low-risk feature with equal access"))
        if reason:
            continue
        first = group[0]
        first["prompt"] = "\n\n".join(f"{t['title']}\n{t['prompt']}" for t in group)
        first["checks"] = [argv for t in group for argv in t["checks"]]
        first["classification"]["confidence"] = min(t["classification"]["confidence"] for t in group)
        aliases.update(dict.fromkeys(ids[1:], first["id"]))

    plan["tasks"] = [t for t in tasks if t["id"] not in aliases]
    for task in plan["tasks"]:
        if task.get("depends_on"):
            task["depends_on"] = [aliases.get(dep, dep) for dep in task["depends_on"]]
    goal = plan["goal"]
    goal["next_action"] = aliases.get(goal["next_action"], goal["next_action"])
    plan["sizing"] = dict(proposed_tasks=len(tasks), planned_sessions=len(plan["tasks"]),
                          decisions=decisions)
    return validate(plan)
