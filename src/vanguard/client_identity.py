"""Best-effort client identification without inspecting credentials or chat history."""

import json
import os
import re
import tomllib
from pathlib import Path

_CLIENT_NAMES = {
    "codex": "codex", "codex-cli": "codex", "codex-mcp-client": "codex",
    "opencode": "opencode", "opencode-cli": "opencode", "open-code": "opencode",
    "pi": "pi", "pi-coding-agent": "pi", "@mariozechner/pi-coding-agent": "pi",
}
_CLIENT_ENV = {
    "codex": ("CODEX_THREAD_ID", "CODEX_SESSION_ID"),
    "opencode": ("OPENCODE_SESSION_ID", "OPENCODE"),
    "pi": ("PI_CODING_AGENT_DIR", "PI_CODING_AGENT_SESSION_DIR"),
}
_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,95}\Z")
_CREDENTIAL = re.compile(r"(?:^|[/:._-])(?:sk-|sk_|ghp_|github_pat_|xox[baprs]-|bearer)", re.I)
_MODEL_PROVIDERS = {"openai", "anthropic", "google", "openrouter", "ollama", "lmstudio", "azure"}
_SUPPORTED_CLIENTS = frozenset(_CLIENT_ENV)


def _identifier(value):
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value) or _CREDENTIAL.search(value):
        return None
    return value


def _read_config(path, *, toml=False, jsonc=False):
    try:
        with path.open("rb") as stream:
            data = stream.read(1_048_577)
        if len(data) > 1_048_576:
            return {}
        text = data.decode("utf-8-sig")
        if jsonc:
            # Keep quoted strings intact while removing comments and trailing commas.
            tokens = r'"(?:\\.|[^"\\])*"|//[^\r\n]*|/\*[\s\S]*?\*/'
            text = re.sub(tokens, lambda match: match[0] if match[0].startswith('"') else " ", text)
            text = re.sub(r'"(?:\\.|[^"\\])*"|,(?=\s*[}\]])',
                          lambda match: "" if match[0] == "," else match[0], text)
        parsed = tomllib.loads(text) if toml else json.loads(text)
        return parsed if isinstance(parsed, dict) else {}
    except (OSError, UnicodeError, ValueError, RecursionError):
        return {}


def _configured_defaults(client, env, home):
    if client == "codex":
        root = Path(env.get("CODEX_HOME") or home / ".codex").expanduser()
        config = _read_config(root / "config.toml", toml=True)
        provider = config.get("model_provider", "openai") if config else None
        return _identifier(provider), _identifier(config.get("model"))
    if client == "pi":
        root = Path(env.get("PI_CODING_AGENT_DIR") or home / ".pi" / "agent").expanduser()
        config = _read_config(root / "settings.json")
        return _identifier(config.get("defaultProvider")), _identifier(config.get("defaultModel"))
    if client == "opencode":
        root = Path(env.get("XDG_CONFIG_HOME") or home / ".config").expanduser() / "opencode"
        path = root / "opencode.jsonc"
        if not path.is_file():
            path = root / "opencode.json"
        model = _identifier(_read_config(path, jsonc=path.suffix == ".jsonc").get("model"))
        if model and "/" in model:
            provider, model = model.split("/", 1)
            return _identifier(provider), _identifier(model)
    return None, None


def opencode_model(repo, identity, *, environ=None, home=None):
    """Resolve an explicit client model or OpenCode's configured default, without credentials."""
    env = os.environ if environ is None else environ
    home = Path(home) if home else Path.home()
    model = None
    if identity.get("model_source") == "declared":
        model = identity.get("model")
        if model and "/" not in model and identity.get("provider"):
            model = f"{identity['provider']}/{model}"
    if not model:
        roots = [Path(repo), Path(env.get("XDG_CONFIG_HOME") or home / ".config") / "opencode"]
        for root in roots:
            for filename in ("opencode.jsonc", "opencode.json"):
                path = root / filename
                if path.is_file():
                    model = _read_config(path, jsonc=path.suffix == ".jsonc").get("model")
                    if model:
                        break
            if model:
                break
    model = _identifier(model)
    if not model or "/" not in model or not all(model.split("/", 1)):
        raise ValueError("Set an OpenCode model as provider/model in the opencode profile or OpenCode config")
    return model


def detect_client(client_info=None, environ=None, *, home=None):
    """Report evidence and uncertainty. MCP clientInfo is self-reported, not authenticated."""
    env = os.environ if environ is None else environ
    name = client_info.get("name", "") if isinstance(client_info, dict) else ""
    client = _CLIENT_NAMES.get(name.strip().lower()) if isinstance(name, str) else None
    signals = {candidate: [key for key in keys if env.get(key)]
               for candidate, keys in _CLIENT_ENV.items()}
    signals = {candidate: keys for candidate, keys in signals.items() if keys}
    hint = env.get("VANGUARD_CLIENT_HINT")
    hint = hint if isinstance(hint, str) and hint in _SUPPORTED_CLIENTS else None
    handshake_client = client
    if client:
        source = "mcp-initialize"
    elif hint:
        client, source = hint, "client-registration"
    elif len(signals) == 1:
        client = next(iter(signals))
        source = "environment-heuristic"
    else:
        source = "ambiguous" if signals else "unknown"

    provider = _identifier(env.get("VANGUARD_CLIENT_PROVIDER"))
    model = _identifier(env.get("VANGUARD_CLIENT_MODEL"))
    provider_source = "declared" if provider else "unknown"
    model_source = "declared" if model else "unknown"
    if not provider and model and "/" in model:
        prefix = model.split("/", 1)[0].lower()
        if prefix in _MODEL_PROVIDERS:
            provider, provider_source = prefix, "model-prefix-heuristic"
    if client and not provider and not model:
        provider, model = _configured_defaults(client, env, Path(home) if home else Path.home())
        provider_source = "configured-default" if provider else "unknown"
        model_source = "configured-default" if model else "unknown"
    return {"client": client, "source": source, "registration_hint": hint,
            "hint_conflict": bool(handshake_client and hint and handshake_client != hint),
            "environment_signals": signals,
            "provider": provider, "provider_source": provider_source,
            "model": model, "model_source": model_source}


def mcp_client_identity(context):
    """Read the current MCP session's initialization metadata when available."""
    params = context.session.client_params
    info = params.clientInfo if params else None
    return detect_client({"name": info.name} if info else None)
