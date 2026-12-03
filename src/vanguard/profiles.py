"""Resolve configured profiles and recover the saved selection for a continuation."""

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT_PROFILE = "openai_compatible"
HTTP_BACKENDS = frozenset({"local", "openai-compatible"})
SUPPORTED_BACKENDS = HTTP_BACKENDS | {"codex", "hermes", "opencode", "claude"}


def local_fallback(selected):
    """Validate an explicit loopback-only fallback before any provider call."""
    fallback = selected.get("fallback")
    if fallback is None:
        return None
    if (selected.get("backend") != "local" or not isinstance(fallback, dict)
            or set(fallback) - {"base_url", "model", "key_env"}):
        raise ValueError("fallback requires a local backend and base_url, model, optional key_env")
    try:
        url = urlsplit(fallback.get("base_url", ""))
        valid = (url.scheme in ("http", "https") and url.hostname in ("localhost", "127.0.0.1", "::1")
                 and not (url.username or url.password or url.query or url.fragment))
        _ = url.port
    except (TypeError, ValueError):
        valid = False
    if not valid:
        raise ValueError("fallback must use a loopback HTTP(S) endpoint without credentials")
    model, key = fallback.get("model"), fallback.get("key_env")
    if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}", model):
        raise ValueError("fallback requires a bounded model identifier")
    if key is not None and (not isinstance(key, str) or not re.fullmatch(r"[A-Z_][A-Z0-9_]{0,127}", key)):
        raise ValueError("fallback key_env must name an environment variable")
    return {"backend": "local", "base_url": fallback["base_url"], "model": model, "key_env": key}


def resolve_profile(cfg, name=None):
    candidate = name or cfg.get("default_profile", DEFAULT_PROFILE)
    try:
        selected = dict(cfg.get("profiles", {})[candidate])
    except KeyError:
        raise ValueError(f"Unknown agent profile: {candidate}") from None
    if selected.get("backend") not in SUPPORTED_BACKENDS:
        raise ValueError(f"Unsupported backend for profile {candidate!r}")
    if selected["backend"] == "openai-compatible" and not selected.get("base_url"):
        raise ValueError(f"Profile {candidate!r} requires base_url")
    effort = selected.get("reasoning_effort")
    if (effort is not None
            and effort not in ("none", "minimal", "low", "medium", "high", "xhigh", "max")):
        raise ValueError(f"Unsupported reasoning_effort for profile {candidate!r}: {effort!r}")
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
    if not isinstance(selected, dict) or selected.get("backend") not in SUPPORTED_BACKENDS:
        return None
    if selected["backend"] == "hermes" and not all(selected.get(key) for key in ("executable", "home")):
        return None
    if selected["backend"] == "opencode" and not selected.get("model"):
        return None
    if selected["backend"] == "openai-compatible" and not selected.get("base_url"):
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
