"""Resolve configured profiles and recover the saved selection for a continuation."""

import json
import re
from dataclasses import dataclass
from ipaddress import ip_address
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

FCC_BASE_URL = "http://127.0.0.1:8082"
ANTHROPIC_BASE_URL = "https://api.anthropic.com"
FCC_TOKEN_ENV = "ANTHROPIC_AUTH_TOKEN"
_RESERVED_CLAUDE_KEY_ENVS = frozenset({
    "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC",
    "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL",
})


@dataclass(frozen=True)
class ClaudeTransport:
    kind: str
    base_url: str
    key_env: str


def _fcc_origin(value):
    error = "FCC base_url must be an HTTP(S) loopback origin with an optional port."
    if not isinstance(value, str) or not re.fullmatch(
        r"https?://(?:[A-Za-z0-9.]+|\[[0-9A-Fa-f:]+\])(?::[1-9][0-9]{0,4})?/?", value
    ):
        raise ValueError(error)
    try:
        url = urlsplit(value)
        port = url.port
        # Pin localhost to a literal so name resolution cannot change the recipient.
        host = url.hostname
        address = ip_address("127.0.0.1" if host == "localhost" else host)
    except ValueError:
        raise ValueError(error) from None
    if not address.is_loopback:
        raise ValueError(error)
    host = f"[{address}]" if address.version == 6 else str(address)
    return f"{url.scheme}://{host}" + (f":{port}" if port is not None else "")


def claude_transport(selected):
    kind = selected.get("transport", "direct")
    if kind == "fcc":
        base_url = _fcc_origin(selected.get("base_url", FCC_BASE_URL))
        name = selected.get("key_env", FCC_TOKEN_ENV)
    elif kind == "direct":
        base_url = ANTHROPIC_BASE_URL
        if selected.get("base_url", base_url) != base_url:
            raise ValueError("Direct Claude base_url must be https://api.anthropic.com.")
        name = selected.get("key_env", "ANTHROPIC_API_KEY")
        if "transport" in selected and name != "ANTHROPIC_API_KEY":
            raise ValueError("Direct Claude requires ANTHROPIC_API_KEY.")
        if isinstance(name, str) and name.upper() == FCC_TOKEN_ENV:
            raise ValueError("Claude routes using ANTHROPIC_AUTH_TOKEN must specify the FCC transport.")
    else:
        raise ValueError("Claude transport must be fcc or direct.")
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError("Claude key_env must name an environment variable.")
    if name.upper() in _RESERVED_CLAUDE_KEY_ENVS:
        raise ValueError("Claude key_env cannot name a reserved execution variable.")
    model = selected.get("model")
    if model is not None and (not isinstance(model, str) or not model.strip() or not model.isprintable()):
        raise ValueError("Claude model must be a nonempty printable model ID.")
    return ClaudeTransport(kind, base_url, name)


def configured_claude_route(selected):
    route = claude_transport(selected)
    return {**selected, "base_url": route.base_url, "key_env": route.key_env}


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
        selected["profile"] = candidate
        selected = configured_claude_route(selected)
    return candidate, selected


def claude_key_env(selected):
    return claude_transport(selected).key_env


def authorize_codex(selected, root, account_status):
    if selected["backend"] == "codex":
        account_status({"profiles": {"codex": selected}}, root, require_chatgpt=True)


def saved_runtime(run_dir):
    path = Path(run_dir) / "runtime.json"
    try:
        runtime = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except ValueError:
        return {}
    return runtime if isinstance(runtime, dict) else {}


def _restorable_claude(selected):
    profile = selected.get("profile")
    if not isinstance(profile, str) or not profile.strip() or not profile.isprintable():
        return False
    if "transport" in selected and not {"base_url", "key_env"} <= selected.keys():
        return False
    try:
        claude_transport(selected)
    except ValueError:
        return False
    return True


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
    if selected["backend"] == "claude" and not _restorable_claude(selected):
        return None
    routes = runtime.get("routes", {})
    if not isinstance(routes, dict) or any(
        not isinstance(route, dict) or route.get("backend") not in SUPPORTED_BACKENDS
        or (route["backend"] == "claude" and not _restorable_claude(route))
        for route in routes.values()
    ):
        return None
    return selected


def require_resume_profile(runtime, name):
    if not name and saved_selection(runtime) is None:
        raise ValueError("Saved run has no recoverable profile. Specify --profile explicitly to resume.")
