"""Explain configured worker data boundaries without contacting providers."""

import ipaddress
from urllib.parse import urlsplit

from .profiles import HTTP_BACKENDS, local_fallback, resolve_profile

BOUNDARIES = {"loopback_endpoint", "configured_endpoint", "external_cli_provider"}
DATA_CLASSES = {"unclassified", "public", "internal", "confidential", "restricted"}


def _endpoint_boundary(url):
    try:
        host = urlsplit(url).hostname
        if host == "localhost" or (host and ipaddress.ip_address(host).is_loopback):
            return "loopback_endpoint"
    except (ValueError, TypeError):
        pass
    return "configured_endpoint" if url else "unknown_endpoint"


def explain_routes(plan, routes, policy=None):
    """Describe configured boundaries. This report does not enforce network isolation."""
    tasks = []
    for task in plan["tasks"]:
        role = task.get("role", "implementer")
        route = routes.get(role, {})
        backend = route.get("backend")
        if backend in HTTP_BACKENDS:
            boundary = _endpoint_boundary(route.get("base_url", "http://127.0.0.1:1234/v1"))
            data = ["task", "specification", "instructions", "project_memory", "conversation", "tool_results"]
        elif backend in ("codex", "hermes", "opencode"):
            boundary = "external_cli_provider"
            data = ["task", "specification", "workspace_access_via_cli"]
        else:
            boundary, data = "unknown", ["unknown"]
        fallback = local_fallback(route)
        tasks.append({"task": task["id"], "role": role, "backend": backend,
                      "boundary": boundary, "possible_data": data,
                      **({"fallback_boundary": "loopback_endpoint"} if fallback else {})})
    classification = (plan.get("control_plane") or {}).get("data_class", "unclassified")
    enforcement = "informational"
    if policy is not None:
        if not isinstance(policy, dict) or set(policy) != {"data_class", "allowed_boundaries"}:
            raise ValueError("data_policy requires data_class and allowed_boundaries")
        trusted = policy["data_class"]
        allowed = policy["allowed_boundaries"]
        if (not isinstance(trusted, str) or trusted not in DATA_CLASSES or not isinstance(allowed, list)
                or any(not isinstance(item, str) or item not in BOUNDARIES for item in allowed)):
            raise ValueError("Invalid data_policy classification or boundaries")
        declared = (plan.get("control_plane") or {}).get("data_class")
        if declared is not None and declared != trusted:
            raise ValueError("Plan data class differs from the configured repository policy")
        classification = trusted
        enforcement = "allowed" if all(task["boundary"] in allowed and
                                       task.get("fallback_boundary", task["boundary"]) in allowed
                                       for task in tasks) else "blocked"
    return {"data_class": classification, "tasks": tasks, "enforcement": enforcement,
            "notes": ["Provider and CLI behavior may add data beyond these categories.",
                      "Planner, optional web search and memory exports have separate boundaries.",
                      "No credentials or endpoint addresses are included."]}


def enforce_policy(plan, routes, policy):
    """Reject disallowed worker routes when a trusted local policy is configured."""
    if policy is None:
        return None
    report = explain_routes(plan, routes, policy)
    if report["enforcement"] == "blocked":
        raise ValueError("Worker route blocked by configured data_policy")
    return report


def configured_routes(cfg, profile=None):
    """Resolve the same default role routes used by a fresh CLI run."""
    _, selected = resolve_profile(cfg, profile)
    routes = {}
    for role in ("implementer", "reviewer", "researcher"):
        name = cfg.get("roles", {}).get(role) if profile is None else None
        routes[role] = resolve_profile(cfg, name)[1] if name else selected
    return routes
