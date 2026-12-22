"""Derive the human approval gate from what a plan actually does.

``risk_review`` is written by the planning model, so it cannot be the only
reason to skip a human. Vanguard derives a second, independent gate from the
plan's observable content: the acceptance-check commands it will execute and
the repository paths it will touch. The declared review is still reported, but
only ever adds to the derived gate - never replaces it.
"""

import re

# Command prefixes that only read state or run the project's own quality gates.
# Everything else needs a human, including shells, interpreters, installers and
# any command that is not recognised at all.
READ_ONLY_PREFIXES = (
    ("git", "status"), ("git", "diff"), ("git", "log"), ("git", "show"), ("git", "rev-parse"),
    ("git", "ls-files"), ("git", "describe"), ("git", "shortlog"), ("git", "cat-file"),
    ("git", "grep"), ("git", "tag", "--list"), ("git", "branch", "--list"),
    ("pytest",), ("python", "-m", "pytest"), ("python3", "-m", "pytest"),
    ("uv", "run", "pytest"), ("uv", "run", "ruff"),
    ("ruff",), ("python", "-m", "ruff"), ("python3", "-m", "ruff"),
    ("node", "--test"), ("npx", "--no-install", "tsc", "--noEmit"),
    ("npm", "test"), ("npm", "run", "test"), ("npm", "run", "lint"), ("npm", "run", "build"),
    ("pnpm", "test"), ("pnpm", "run", "test"), ("pnpm", "run", "lint"),
    ("cargo", "test"), ("cargo", "check"), ("cargo", "clippy"),
    ("go", "test"), ("go", "vet"), ("dotnet", "test"), ("dotnet", "build"),
    ("mypy",), ("python", "-m", "mypy"),
)

# Paths where a mistake is expensive to notice after the fact.
SENSITIVE_PATH = re.compile(
    r"(^|/)(\.git|\.github|\.gitlab|\.circleci|\.vscode|\.idea)(/|$)"
    r"|(^|/)(harness\.toml|pyproject\.toml|package\.json|uv\.lock|poetry\.lock"
    r"|requirements[^/]*\.txt|Dockerfile[^/]*|docker-compose[^/]*\.ya?ml|\.env[^/]*"
    r"|\.npmrc|\.pypirc|id_rsa[^/]*)$",
    re.IGNORECASE,
)

SHELL_NAMES = {"cmd", "cmd.exe", "powershell", "powershell.exe", "pwsh", "bash", "sh", "zsh",
               "wsl", "sudo", "runas", "reg", "regedit", "schtasks", "sc"}
NETWORK_NAMES = {"pip", "pip3", "npm", "pnpm", "yarn", "uv", "poetry", "cargo", "go", "dotnet",
                 "winget", "choco", "apt", "apt-get", "curl", "wget", "ssh", "scp", "gh"}


def _argv(value):
    # ``{python}`` is the repo's placeholder for the current interpreter.
    return ["python" if str(part) == "{python}" else str(part)
            for part in value] if isinstance(value, (list, tuple)) else []


def _is_read_only(argv):
    if not argv:
        return False
    lowered = [part.lower() for part in argv]
    if lowered[0] in SHELL_NAMES:
        return False
    return any(tuple(lowered[:len(prefix)]) == prefix for prefix in READ_ONLY_PREFIXES)


def _normalise(path):
    return str(path).replace("\\", "/").strip()


def _inspect(owner, checks, paths, reasons):
    for raw in checks or []:
        argv = _argv(raw)
        if not _is_read_only(argv):
            reasons.append(f"Task {owner} runs a command outside the read-only allowlist: "
                           f"{' '.join(argv[:4]) or '(empty)'}")
        elif argv and argv[0].lower() in NETWORK_NAMES:
            reasons.append(f"Task {owner} may reach the network: {' '.join(argv[:3])}")
    for raw in paths or []:
        path = _normalise(raw)
        if ".." in path.split("/"):
            reasons.append(f"Task {owner} touches a path outside the project: {path}")
        elif SENSITIVE_PATH.search(path):
            reasons.append(f"Task {owner} touches a sensitive path: {path}")


def derive(plan):
    """Return ``{"required": bool, "reasons": [...]}`` for one plan."""
    reasons = []
    tasks = plan.get("tasks") if isinstance(plan, dict) else None
    if not isinstance(tasks, list):
        # Nothing to inspect; the plan cannot run without tasks anyway.
        return {"required": False, "reasons": [], "inspected": False}
    for task in tasks:
        if not isinstance(task, dict):
            reasons.append("A task entry is not an object.")
            continue
        risk = task.get("risk_review") or {}
        if isinstance(risk, dict) and (risk.get("risk") in ("high", "unassessed")
                                      or risk.get("human_gate_required") is True):
            reasons.append(f"Task {task.get('id') or '?'} requires human risk review.")
        _inspect(task.get("id") or "?", task.get("checks"), task.get("paths"), reasons)
    # Integration checks run after every task, so they go through the same gate.
    _inspect("integration", plan.get("integration_checks"), [], reasons)
    return {"required": bool(reasons), "reasons": reasons[:20]}


def declared(plan):
    risk = plan.get("risk_review") if isinstance(plan, dict) else None
    if not isinstance(risk, dict):
        return {"required": True, "risk": "unassessed",
                "reason": "The planner did not declare a risk review."}
    required = (risk.get("risk") in ("high", "unassessed")
                or risk.get("human_gate_required") is not False)
    return {"required": bool(required), "risk": risk.get("risk"),
            "human_gate_required": risk.get("human_gate_required")}


def evaluate(plan):
    """One decision plus the evidence behind it, safe to show to a human."""
    derived = derive(plan)
    review = declared(plan)
    revision_required = isinstance(plan, dict) and plan.get("revision") is not None
    reasons = list(derived["reasons"])
    if revision_required:
        reasons.append("A revised plan requires a new human review.")
    if not reasons and review["required"]:
        reasons = [review.get("reason") or "The declared risk review requires approval."]
    return {"required": derived["required"] or review["required"] or revision_required,
            "derived": derived, "declared": review,
            "revision_required": revision_required, "summary": reasons}
