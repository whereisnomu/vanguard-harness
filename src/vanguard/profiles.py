"""Resolve configured profiles and recover the saved selection for a continuation."""

import json
import re
from pathlib import Path

DEFAULT_PROFILE = "hermes"


def resolve_profile(cfg, name=None):
    candidate = name or cfg.get("default_profile", DEFAULT_PROFILE)
    try:
        selected = dict(cfg.get("profiles", {})[candidate])
    except KeyError:
        raise ValueError(f"Unknown agent profile: {candidate}") from None
    if not name and selected["backend"] == "codex":
        raise ValueError("Select a Codex worker profile explicitly.")
    if selected["backend"] == "claude":
        if not name:
            raise ValueError("Select a Claude profile explicitly.")
        claude_key_env(selected)
        selected["profile"] = candidate
    return candidate, selected


def claude_key_env(selected):
    name = selected.get("key_env", "ANTHROPIC_API_KEY")
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError("Claude key_env must name an environment variable.")
    return name


def authorize_codex(selected, root, account_status):
    if selected["backend"] == "codex":
        account_status({"profiles": {"codex": selected}}, root, require_chatgpt=True)


def saved_runtime(run_dir):
    path = Path(run_dir) / "runtime.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def saved_selection(runtime):
    selected = runtime.get("selected")
    if not isinstance(selected, dict) or selected.get("backend") not in ("local", "codex", "hermes", "claude"):
        return None
    if selected["backend"] == "hermes" and not all(selected.get(key) for key in ("executable", "home")):
        return None
    if selected["backend"] == "claude":
        if not isinstance(selected.get("profile"), str) or not selected["profile"]:
            return None
        try:
            claude_key_env(selected)
        except ValueError:
            return None
    return selected


def require_resume_profile(runtime, name):
    if not name and saved_selection(runtime) is None:
        raise ValueError("Saved run has no recoverable profile. Specify --profile explicitly to resume.")
