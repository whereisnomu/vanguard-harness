"""Resolve configured profiles and recover the saved selection for a continuation."""

import json
from pathlib import Path

DEFAULT_PROFILE = "hermes"


def resolve_profile(cfg, name=None):
    candidate = name or cfg.get("default_profile", DEFAULT_PROFILE)
    try:
        selected = dict(cfg.get("profiles", {})[candidate])
    except KeyError:
        raise ValueError(f"Unknown agent profile: {candidate}") from None
    effort = selected.get("reasoning_effort")
    if (effort is not None
            and effort not in ("none", "minimal", "low", "medium", "high", "xhigh", "max")):
        raise ValueError(f"Unsupported reasoning_effort for profile {candidate!r}: {effort!r}")
    return candidate, selected


def authorize_codex(selected, root, account_status):
    if selected["backend"] == "codex":
        account_status({"profiles": {"codex": selected}}, root, require_chatgpt=True)


def saved_runtime(run_dir):
    path = Path(run_dir) / "runtime.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def saved_selection(runtime):
    selected = runtime.get("selected")
    if not isinstance(selected, dict) or selected.get("backend") not in ("local", "codex", "hermes"):
        return None
    if selected["backend"] == "hermes" and not all(selected.get(key) for key in ("executable", "home")):
        return None
    return selected


def require_resume_profile(runtime, name):
    if not name and saved_selection(runtime) is None:
        raise ValueError("Saved run has no recoverable profile. Specify --profile explicitly to resume.")
