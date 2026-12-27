"""Connect supported chat clients to the local, persistent Vanguard runtime."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

from . import __version__, paths
from .process import CHECK_ENV_ALLOWLIST

ROOT = paths.install_root()
SKILL_NAME = "vanguard-orchestrator"
MCP_NAME = "vanguard"
GATED_TOOLS = ("vanguard_run_task", "vanguard_resume_task")
SERVER_ARGS = ["-m", "vanguard.mcp_server"]
CONFIG_ENV_VAR = "VANGUARD_CONFIG"
CLIENT_HINT_ENV = "VANGUARD_CLIENT_HINT"
OPENCODE_EXE_ENV = "VANGUARD_OPENCODE_EXE"
OPENCODE_DESKTOP_EXE = Path("Programs/ai.opencode.desktop/resources/opencode-cli.exe")
WINSTALL_HINT = 'uv tool install "vanguard-harness[clients]"'
_WINDOWS = sys.platform == "win32"


def require_mcp():
    """Fail before a client config is modified when the server cannot start."""
    try:
        import mcp  # noqa: F401
    except ImportError:
        raise ValueError(
            "The 'mcp' package is missing, so a registered server would fail to start. "
            f'Install it with: {WINSTALL_HINT}'
        ) from None
    return True


def require_skills():
    """Fail before a client config is modified when bundled skills are missing."""
    directory = paths.skills_dir()
    names = paths.vanguard_skills()
    missing = [name for name in names if not (directory / name / "SKILL.md").is_file()]
    if not names or not (directory / SKILL_NAME / "SKILL.md").is_file() or missing:
        raise ValueError(
            f"Vanguard client skills are missing from {directory}; reinstall the package or run "
            "from a checkout that has .agents/skills.")
    return names


def _server_env(config_file, root):
    """Pin the server's configuration only when cwd discovery cannot find it.

    The registered server starts in ``root``; a regular ``harness.toml`` there
    is discovered deterministically, so no environment variable is needed and
    re-registering stays idempotent. A custom name or location is pinned so the
    server cannot silently pick a different file.
    """
    if not config_file:
        return {}
    candidate = Path(config_file).expanduser().resolve()
    cwd = Path(root).expanduser().resolve()
    if candidate.name == "harness.toml" and candidate.parent == cwd:
        return {}
    return {CONFIG_ENV_VAR: str(candidate)}


def _client_env(client, env):
    return {**env, CLIENT_HINT_ENV: client}


@dataclass(frozen=True)
class OpenCodeExecutable:
    status: str
    path: str | None = None
    source: str | None = None
    message: str | None = None


def resolve_opencode():
    """Use PATH, then an absolute VANGUARD_OPENCODE_EXE, then Windows Desktop.

    An explicitly set but invalid override stops discovery instead of silently
    running a different binary. The variable takes a path, not a quoted command.
    """
    executable = _opencode_on_path()
    if executable:
        return OpenCodeExecutable("found", executable, "path")
    override = os.environ.get(OPENCODE_EXE_ENV)
    if override is not None:
        candidate = Path(override)
        if _is_opencode_executable(candidate):
            return OpenCodeExecutable("found", str(candidate), "environment")
        return OpenCodeExecutable(
            "invalid-override",
            message=f"Set {OPENCODE_EXE_ENV} to an absolute executable path without quotes or arguments, "
                    "or unset it to allow Desktop discovery.",
        )
    local_appdata = os.environ.get("LOCALAPPDATA") if _WINDOWS else None
    if local_appdata:
        candidate = Path(local_appdata) / OPENCODE_DESKTOP_EXE
        if _is_opencode_executable(candidate):
            return OpenCodeExecutable("found", str(candidate), "windows-desktop")
    return OpenCodeExecutable(
        "not-installed", message=f"OpenCode was not found. Add an existing CLI to PATH or set {OPENCODE_EXE_ENV}."
    )


def _is_opencode_executable(candidate):
    try:
        return (candidate.is_absolute() and candidate.is_file()
                and (candidate.suffix.lower() == ".exe" if _WINDOWS else os.access(candidate, os.X_OK)))
    except (OSError, ValueError):
        return False


def _opencode_on_path():
    if not _WINDOWS:
        candidate = shutil.which("opencode")
        return os.path.abspath(candidate) if candidate else None
    # Windows shutil.which may implicitly search the current directory. Probe
    # each non-empty PATH entry explicitly so a project-local binary cannot win.
    for directory in os.environ.get("PATH", "").split(os.pathsep):
        if not directory:
            continue
        candidate = Path(directory) / "opencode.exe"
        if candidate.is_file():
            return str(candidate.resolve())
    return None


def connect_codex(root=ROOT, *, home=None, config_dir=None, executable=None,
                  python_executable=None, runner=None, config_file=None):
    """Register Vanguard in Codex, require confirmation for run/resume, and install its skills."""
    require_mcp()
    require_skills()
    root = Path(root).expanduser().resolve()
    user_home = Path(home).expanduser().resolve() if home else Path.home()
    config_path = (Path(config_dir).expanduser().resolve() / "config.toml" if config_dir
                   else _client_config("codex", user_home))
    python = _mcp_python_executable(python_executable)
    legacy = {"command": python, "args": SERVER_ARGS, "env": _server_env(config_file, root)}
    expected = {**legacy, "env": _client_env("codex", legacy["env"])}
    cfg = _read_toml(config_path)
    existing = _object(cfg, "mcp_servers").get(MCP_NAME)
    changed = False

    if existing is not None:
        if _codex_matches(existing, legacy):
            _codex_approval_additions(cfg)  # Validate existing approval policies before changing the file.
            _add_codex_client_hint(config_path, existing)
            cfg = _read_toml(config_path)
            existing = _object(cfg, "mcp_servers").get(MCP_NAME)
            changed = _codex_matches(existing, expected)
        elif not _codex_matches(existing, expected):
            raise ValueError(f"Codex MCP server '{MCP_NAME}' is already configured differently in {config_path}; "
                             "existing settings were preserved.")
    else:
        codex = _codex_executable(root, executable)
        run = runner or subprocess.run
        process_env = dict(os.environ)
        process_env["CODEX_HOME"] = str(config_path.parent)
        env_flags = [part for key, value in expected["env"].items()
                     for part in ("--env", f"{key}={value}")]
        result = run([codex, "mcp", "add", MCP_NAME, *env_flags, "--", python, *expected["args"]], cwd=root,
                     env=process_env, capture_output=True, text=True, timeout=60, check=False)
        if result.returncode:
            raise RuntimeError(f"Codex could not register Vanguard MCP (exit {result.returncode}).")
        cfg = _read_toml(config_path)
        existing = _object(cfg, "mcp_servers").get(MCP_NAME)
        if not _codex_matches(existing, expected):
            raise RuntimeError(f"Codex reported success but its config does not contain the expected server: "
                               f"{config_path}")
        changed = True

    _ensure_codex_approval(config_path, cfg)
    installed = _install_skills(root, user_home)
    return {"client": "codex", "config": str(config_path), "server": MCP_NAME,
            "registered": changed, "skill": str(user_home / ".agents" / "skills" / SKILL_NAME),
            "skill_installed": installed.get(SKILL_NAME) == "installed",
            "skills": installed, "warnings": _skill_warnings(installed), "restart_required": True}


def connect_opencode(root=ROOT, *, home=None, python_executable=None, config_file=None):
    """Merge a local stdio MCP server and approval prompts into OpenCode's user config."""
    require_mcp()
    require_skills()
    root = Path(root).expanduser().resolve()
    user_home = Path(home).expanduser().resolve() if home else Path.home()
    config_path = _client_config("opencode", user_home)
    jsonc_path = config_path.with_suffix(".jsonc")
    if jsonc_path.exists():
        raise ValueError(f"Found {jsonc_path}. It is JSONC, so Vanguard leaves it untouched. "
                         "Add the generated server block from docs/CLIENT-CONNECTIONS.md manually, "
                         "or migrate the file to valid JSON first.")

    document = _read_json(config_path)

    python = _mcp_python_executable(python_executable)
    env = _server_env(config_file, root)
    server = _opencode_server(python, root, _client_env("opencode", env))
    servers = _object(_object(document, "mcp"), "servers")
    changed = _register(servers, server, config_path, _opencode_server(python, root, env))

    permissions = document.setdefault("permissions", [])
    if not isinstance(permissions, list):
        raise ValueError("OpenCode permissions must be an array")
    for tool in GATED_TOOLS:
        action = f"{MCP_NAME}_{tool}"
        policy = _opencode_policy(permissions, action)
        if policy not in (None, "ask"):
            raise ValueError(f"OpenCode permission for {action} is not 'ask'; existing settings were preserved.")
        if policy is None:
            permissions.append({"action": action, "resource": "*", "effect": "ask"})
            changed = True

    if changed or not config_path.exists():
        _atomic_json(config_path, document)
    installed = _install_skills(root, user_home)
    return {"client": "opencode", "config": str(config_path), "server": MCP_NAME,
            "configured": changed, "skill": str(user_home / ".agents" / "skills" / SKILL_NAME),
            "skill_installed": installed.get(SKILL_NAME) == "installed",
            "skills": installed, "warnings": _skill_warnings(installed), "restart_required": True}


def connect_pi(root=ROOT, *, home=None, python_executable=None, config_file=None):
    """Register a user-level stdio server without granting Pi project trust."""
    require_mcp()
    require_skills()
    root = Path(root).expanduser().resolve()
    home = Path(home).expanduser().resolve() if home else Path.home()
    path = _client_config("pi", home)
    document = _read_json(path)
    python = _mcp_python_executable(python_executable)
    env = _server_env(config_file, root)
    changed = _register(_object(document, "mcpServers"), _pi_server(python, _client_env("pi", env)),
                        path, _pi_server(python, env))
    if changed:
        _atomic_json(path, document)
    installed = _install_skills(root, home)
    return {"client": "pi", "config": str(path), "server": MCP_NAME, "configured": changed,
            "skill": str(home / ".agents" / "skills" / SKILL_NAME),
            "skill_installed": installed.get(SKILL_NAME) == "installed", "skills": installed,
            "warnings": _skill_warnings(installed),
            "restart_required": True, "approval": "manual",
            "next": "Restart Pi. Review any project trust prompt yourself; approve Vanguard run/resume explicitly."}


def _skill_warnings(installed):
    messages = []
    for name, status in sorted(installed.items()):
        if status == "conflict":
            messages.append(f"A different {name} skill already exists; it was preserved. "
                            "Remove or update it to receive this version.")
        elif status == "missing-source":
            messages.append(f"The {name} skill has no SKILL.md in this installation.")
    return messages


def check_connection(client, root=ROOT, *, home=None, project=None, python_executable=None,
                     config_file=None):
    """Inspect user registration and probe only the known local Vanguard stdio server."""
    root = Path(root).expanduser().resolve()
    home = Path(home).expanduser().resolve() if home else Path.home()
    project = Path(project or Path.cwd()).resolve()
    path = _client_config(client, home)
    python = _mcp_python_executable(python_executable)
    env = _server_env(config_file, root)
    discovery = None
    if client == "opencode":
        discovery = resolve_opencode()
        executable = discovery.path
    elif client == "codex":
        try:
            executable = _codex_executable(root, None)
        except FileNotFoundError:
            executable = None
    else:
        executable = shutil.which(client)
    result = {"client": client, "executable": "found" if executable else "not-installed",
              "executable_path": executable, "config": str(path), "configuration": "not-configured",
              "handshake": "not-run", "handshake_scope": "direct-stdio", "approval": "not-configured"}
    if discovery is not None:
        result.update(executable=discovery.status, executable_source=discovery.source)
    if client == "pi":
        result.update(approval="manual", project_trust="unverified")
    try:
        result["configuration"], result["approval"] = _registration(client, path, python, root, env)
    except (OSError, ValueError):
        result["configuration"] = "unavailable"
    try:
        require_mcp()
        result["mcp_available"] = True
    except ValueError as error:
        result["mcp_available"] = False
        result["mcp_hint"] = str(error)
    if not executable:
        result["next"] = (discovery.message if discovery is not None else
                          f"Make an existing {client} executable discoverable; nothing was installed.")
    elif client == "pi" and _pi_project_mcp(project):
        result["next"] = "Review Pi project trust and the project MCP overrides in Pi before testing there."
    elif result["configuration"] != "registered":
        result["next"] = (f"Vanguard is registered with a different interpreter, environment or "
                          f"configuration pin than {python}. Review the user configuration, then run "
                          f"vanguard connect {client}."
                          if result["configuration"] == "conflict" else
                          f"Review the user configuration, then run vanguard connect {client}.")
    elif not result["mcp_available"]:
        result["next"] = result["mcp_hint"]
    else:
        status, info = _probe_stdio(python, root, env)
        result["handshake"] = status
        result["server_version"] = info.get("server_version")
        result["expected_version"] = __version__
        result["version_match"] = (info.get("server_version") == __version__
                                    if info.get("server_version") else None)
        if status == "passed" and result["version_match"] is False:
            result["handshake"] = "version-mismatch"
            result["next"] = (f"The registered server reports {info.get('server_version')}, but this "
                              f"installation is {__version__}. Restart the client or run "
                              f"`vanguard connect {client}` with the intended interpreter.")
        else:
            result["next"] = ("Restart the client and confirm Vanguard tools and approval there."
                              if result["handshake"] == "passed" else
                              f"Run `{python} -m vanguard.mcp_server` directly to see the startup error.")
    return result


def _client_config(client, home):
    variable, default, relative = {
        "codex": ("CODEX_HOME", home / ".codex", "config.toml"),
        "opencode": ("XDG_CONFIG_HOME", home / ".config", "opencode/opencode.json"),
        "pi": ("PI_CODING_AGENT_DIR", home / ".pi" / "agent", "mcp.json"),
    }[client]
    return Path(os.environ.get(variable) or default).expanduser().resolve() / relative


def _opencode_server(python, root, env=None):
    server = {"type": "local", "command": [python, *SERVER_ARGS], "cwd": str(root),
              "protocol": "legacy", "codemode": False}
    if env:
        server["environment"] = dict(env)
    return server


def _pi_server(python, env=None):
    server = {"command": python, "args": SERVER_ARGS, "exposure": "direct"}
    if env:
        server["env"] = dict(env)
    return server


def _registration(client, path, python, root, env=None):
    legacy_env = dict(env or {})
    env = _client_env(client, legacy_env)
    if client == "codex":
        server = _object(_read_toml(path), "mcp_servers").get(MCP_NAME)
        policies = []
        matches = any(_codex_matches(server, {"command": python, "args": SERVER_ARGS, "env": candidate})
                      for candidate in (env, legacy_env))
        if isinstance(server, dict):
            tools = _object(server, "tools")
            policies = [_object(tools, tool).get("approval_mode", server.get("default_tools_approval_mode"))
                        for tool in GATED_TOOLS]
        approval = _approval_status(policies, "prompt")
    elif client == "opencode":
        if path.with_suffix(".jsonc").exists():
            return "unavailable", "not-configured"
        document = _read_json(path)
        server = _object(_object(document, "mcp"), "servers").get(MCP_NAME)
        matches = server in (_opencode_server(python, root, env), _opencode_server(python, root, legacy_env))
        permissions = document.get("permissions", [])
        policies = ([_opencode_policy(permissions, f"{MCP_NAME}_{tool}") for tool in GATED_TOOLS]
                    if isinstance(permissions, list) else ["unknown"])
        approval = _approval_status(policies, "ask")
    else:
        server = _object(_read_json(path), "mcpServers").get(MCP_NAME)
        matches = server in (_pi_server(python, env), _pi_server(python, legacy_env))
        approval = "manual"
    status = "registered" if matches else ("not-configured" if server is None else "conflict")
    return status, approval


def _approval_status(policies, expected):
    if any(policy not in (expected, None) for policy in policies):
        return "conflict"
    return "configured" if policies and all(policy == expected for policy in policies) else "not-configured"


def _pi_project_mcp(project):
    ancestors = (project, *project.parents)
    git_root = next((path for path in ancestors if (path / ".git").exists()), project)
    return any((path / ".pi" / "mcp.json").exists() for path in ancestors[:ancestors.index(git_root) + 1])


def _probe_stdio(python, root, env=None):
    try:
        import anyio
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
    except ImportError:
        return "unavailable"

    async def probe():
        # StdioServerParameters replaces the child environment, so keep the
        # variables a local server needs to start a Python process and reach git.
        inherited = {key: value for key, value in os.environ.items()
                     if key.upper() in {*CHECK_ENV_ALLOWLIST, "PYTHONPATH"}}
        server_env = {**inherited, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", **(env or {})}
        params = StdioServerParameters(command=python, args=["-P", *SERVER_ARGS], cwd=root,
                                       env=server_env)
        with anyio.fail_after(10), open(os.devnull, "w", encoding="utf-8") as errlog:
            async with stdio_client(params, errlog=errlog) as streams:
                async with ClientSession(*streams) as session:
                    initialized = await session.initialize()
                    listing = await session.list_tools()
                    version = getattr(getattr(initialized, "serverInfo", None), "version", None)
                    return set(GATED_TOOLS).issubset(tool.name for tool in listing.tools), version

    try:
        ok, version = anyio.run(probe)
        return ("passed" if ok else "failed"), {"server_version": version}
    except Exception:
        return "failed", {}


def _read_json(path):
    try:
        document = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except json.JSONDecodeError:
        raise ValueError(f"Client config is not valid JSON: {path}") from None
    if not isinstance(document, dict):
        raise ValueError(f"Client configuration root must be an object: {path}")
    return document


def _object(parent, key):
    value = parent.setdefault(key, {})
    if not isinstance(value, dict):
        raise ValueError(f"Client config field '{key}' must be an object")
    return value


def _register(servers, server, path, legacy=None):
    if MCP_NAME in servers:
        if legacy is not None and servers[MCP_NAME] == legacy:
            servers[MCP_NAME] = server
            return True
        if servers[MCP_NAME] != server:
            raise ValueError(f"Vanguard MCP is already configured differently in {path}; file was preserved.")
        return False
    servers[MCP_NAME] = server
    return True


def _opencode_policy(permissions, action):
    effective = None
    partial_conflict = False
    for row in permissions:
        if not isinstance(row, dict) or not isinstance(row.get("action"), str):
            return "unknown"
        if not fnmatchcase(action, row["action"]):
            continue
        effect = row.get("effect", "unknown")
        if row.get("resource") == "*":
            effective = effect if isinstance(effect, str) else "unknown"
            partial_conflict = False
        elif effect != "ask":
            partial_conflict = True
    return "conflict" if partial_conflict else effective


def _codex_executable(root, executable):
    if executable:
        candidate = Path(executable).expanduser()
        if candidate.is_absolute() or candidate.parent != Path("."):
            resolved = candidate if candidate.is_absolute() else root / candidate
            if resolved.is_file():
                return str(resolved.resolve())
            raise FileNotFoundError(f"Codex CLI not found: {resolved}")
        resolved = shutil.which(str(executable))
        if resolved:
            return resolved
        raise FileNotFoundError(f"Codex CLI not found on PATH: {executable}")

    harness_config, _ = paths.resolve_config(None)
    if harness_config is None or not harness_config.is_file():
        harness_config = Path(root) / "harness.toml"
    if harness_config.is_file():
        profile = tomllib.loads(harness_config.read_text(encoding="utf-8")).get("profiles", {}).get("codex", {})
        configured = profile.get("executable")
        if configured:
            candidate = Path(configured)
            resolved = candidate if candidate.is_absolute() else root / candidate
            if resolved.is_file():
                return str(resolved.resolve())
    resolved = shutil.which("codex")
    if resolved:
        return resolved
    harness_config, _ = paths.resolve_config(None)
    if harness_config is not None and harness_config.is_file():
        profile = tomllib.loads(harness_config.read_text(encoding="utf-8")).get("profiles", {}).get("codex", {})
        configured = profile.get("executable")
        if configured:
            candidate = Path(configured)
            resolved = candidate if candidate.is_absolute() else harness_config.parent / candidate
            if resolved.is_file():
                return str(resolved.resolve())
    raise FileNotFoundError("Codex CLI was not found; install it or set profiles.codex.executable in harness.toml.")


def _mcp_python_executable(python_executable=None):
    """Use pythonw for Windows MCP clients so stdio servers do not open a console."""
    candidate = Path(python_executable or sys.executable).expanduser().absolute()
    if os.name == "nt" and candidate.name.casefold() == "python.exe":
        hidden = candidate.with_name("pythonw.exe")
        if hidden.is_file():
            return str(hidden)
    return str(candidate)


def _same_command(existing, expected):
    if not isinstance(existing, dict):
        return False
    command = existing.get("command")
    try:
        actual = Path(command).resolve()
        wanted = Path(expected["command"]).resolve()
        same_path = actual == wanted
        if os.name == "nt" and {actual.name.lower(), wanted.name.lower()} == {"python.exe", "pythonw.exe"}:
            same_path = actual.parent == wanted.parent and actual.is_file() and wanted.is_file()
    except (TypeError, OSError):
        same_path = command == expected["command"]
    return same_path and existing.get("args", []) == expected["args"]


def _codex_matches(server, expected):
    return (isinstance(server, dict) and _same_command(server, expected)
            and server.get("enabled", True) is True
            and server.get("env", {}) == expected.get("env", {})
            and not (server.keys() - {"command", "args", "enabled", "env", "tools",
                                      "default_tools_approval_mode"}))


def _read_toml(path):
    path = Path(path)
    if not path.exists():
        return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ValueError(f"Could not read Codex config {path}: {error}") from None


def _add_codex_client_hint(path, server):
    """Upgrade a matching legacy registration only when TOML can be extended safely."""
    if "env" in server:
        return
    original = path.read_bytes()
    newline = b"\r\n" if b"\r\n" in original else b"\n"
    candidate = original + newline * 2 + newline.join(
        [b"[mcp_servers.vanguard.env]", b'VANGUARD_CLIENT_HINT = "codex"', b""])
    try:
        parsed = tomllib.loads(candidate.decode("utf-8"))
    except (UnicodeError, tomllib.TOMLDecodeError):
        return
    if parsed["mcp_servers"][MCP_NAME].get("env") == _client_env("codex", {}):
        additions = _codex_approval_additions(parsed)
        if additions:
            _codex_approval_candidate(path, candidate, additions)
        _atomic_write(path, candidate)


def _codex_approval_additions(cfg):
    servers = cfg.get("mcp_servers", {})
    server = servers.get(MCP_NAME, {})
    tools = _object(server, "tools")
    additions = []
    for tool in GATED_TOOLS:
        policy = _object(tools, tool).get("approval_mode", server.get("default_tools_approval_mode"))
        if policy is not None and policy != "prompt":
            raise ValueError(f"Codex approval for {MCP_NAME}.{tool} is not 'prompt'; "
                             "existing settings were preserved.")
        if policy is None:
            additions.extend([f"[mcp_servers.{MCP_NAME}.tools.{tool}]", 'approval_mode = "prompt"', ""])
    return additions


def _ensure_codex_approval(path, cfg):
    additions = _codex_approval_additions(cfg)
    if additions:
        path = Path(path)
        original = path.read_bytes() if path.exists() else b""
        _atomic_write(path, _codex_approval_candidate(path, original, additions))


def _codex_approval_candidate(path, original, additions):
    newline = "\r\n" if b"\r\n" in original else "\n"
    candidate = original + (newline * 2 + newline.join(additions)).encode("utf-8")
    try:
        tomllib.loads(candidate.decode("utf-8"))
    except tomllib.TOMLDecodeError:
        raise ValueError(f"Could not safely add Codex approval tables to {path}; "
                         "existing settings were preserved.") from None
    return candidate


def _install_skills(root, user_home):
    """Install bundled Vanguard skills and the alias without overwriting local changes."""
    from .intake_workflow import POCOCK_SKILLS

    available = paths.vanguard_skills()
    if SKILL_NAME not in available:
        # A source checkout keeps its skills next to the code; a wheel ships them as assets.
        source = Path(root) / ".agents" / "skills" / SKILL_NAME
        if not (source / "SKILL.md").is_file():
            raise FileNotFoundError(
                f"Vanguard client skills are missing: {paths.skills_dir()}. "
                "Reinstall the package or run from a checkout that has .agents/skills.")
        available = [path.name for path in source.parent.iterdir()
                     if (path.name.startswith("vanguard-") or path.name == "vg")
                     and (path / "SKILL.md").is_file()]
    base = paths.skills_dir()
    available.extend(name for name in POCOCK_SKILLS if (base / name / "SKILL.md").is_file()
                     and name not in available)
    if SKILL_NAME not in available:
        available.append(SKILL_NAME)
    result = {}
    for name in available:
        source = base / name
        if not (source / "SKILL.md").is_file():
            source = Path(root) / ".agents" / "skills" / name
        target = Path(user_home) / ".agents" / "skills" / name
        if not (source / "SKILL.md").is_file():
            result[name] = "missing-source"
            continue
        if target.exists():
            result[name] = "unchanged" if _same_tree(source, target) else "conflict"
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, target)
        result[name] = "installed"
    license_path = base / "POCOCK-LICENSE"
    if license_path.is_file():
        target_license = Path(user_home) / ".agents" / "skills" / "LICENSE-matt-pocock-vanguard.txt"
        if not target_license.exists():
            shutil.copy2(license_path, target_license)
    return result


def _same_tree(left, right):
    left_files = {path.relative_to(left).as_posix(): path for path in left.rglob("*") if path.is_file()}
    right_files = {path.relative_to(right).as_posix(): path for path in right.rglob("*") if path.is_file()}
    return left_files.keys() == right_files.keys() and all(
        left_files[name].read_bytes() == right_files[name].read_bytes() for name in left_files
    )


def _atomic_json(path, document):
    payload = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, payload.encode("utf-8"))


def _atomic_write(path, payload):
    path = Path(path)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(payload)
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
