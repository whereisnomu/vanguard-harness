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

from .cli import ROOT

SKILL_NAME = "vanguard-orchestrator"
MCP_NAME = "vanguard"
GATED_TOOLS = ("vanguard_run_task", "vanguard_resume_task")
SERVER_ARGS = ["-m", "vanguard.mcp_server"]
OPENCODE_EXE_ENV = "VANGUARD_OPENCODE_EXE"
OPENCODE_DESKTOP_EXE = Path("Programs/ai.opencode.desktop/resources/opencode-cli.exe")
_WINDOWS = sys.platform == "win32"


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
                  python_executable=None, runner=None):
    """Register Vanguard in Codex, require confirmation for run/resume, and install its skill."""
    root = Path(root).expanduser().resolve()
    user_home = Path(home).expanduser().resolve() if home else Path.home()
    config_path = (Path(config_dir).expanduser().resolve() / "config.toml" if config_dir
                   else _client_config("codex", user_home))
    python = str(Path(python_executable or sys.executable).expanduser().resolve())
    expected = {"command": python, "args": SERVER_ARGS}
    cfg = _read_toml(config_path)
    existing = _object(cfg, "mcp_servers").get(MCP_NAME)
    changed = False

    if existing is not None:
        if not _codex_matches(existing, expected):
            raise ValueError(f"Codex MCP server '{MCP_NAME}' is already configured differently in {config_path}; "
                             "existing settings were preserved.")
    else:
        codex = _codex_executable(root, executable)
        run = runner or subprocess.run
        process_env = dict(os.environ)
        process_env["CODEX_HOME"] = str(config_path.parent)
        result = run([codex, "mcp", "add", MCP_NAME, "--", python, *expected["args"]], cwd=root,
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
    installed = _install_skill(root, user_home)
    return {"client": "codex", "config": str(config_path), "server": MCP_NAME,
            "registered": changed, "skill": str(user_home / ".agents" / "skills" / SKILL_NAME),
            "skill_installed": installed, "restart_required": True}


def connect_opencode(root=ROOT, *, home=None, python_executable=None):
    """Merge a local stdio MCP server and approval prompts into OpenCode's user config."""
    root = Path(root).expanduser().resolve()
    user_home = Path(home).expanduser().resolve() if home else Path.home()
    config_path = _client_config("opencode", user_home)
    jsonc_path = config_path.with_suffix(".jsonc")
    if jsonc_path.exists():
        raise ValueError(f"Found {jsonc_path}. It is JSONC, so Vanguard leaves it untouched. "
                         "Add the generated server block from docs/CLIENT-CONNECTIONS.md manually, "
                         "or migrate the file to valid JSON first.")

    document = _read_json(config_path)

    python = str(Path(python_executable or sys.executable).expanduser().resolve())
    server = _opencode_server(python, root)
    servers = _object(_object(document, "mcp"), "servers")
    changed = _register(servers, server, config_path)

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
    installed = _install_skill(root, user_home)
    return {"client": "opencode", "config": str(config_path), "server": MCP_NAME,
            "configured": changed, "skill": str(user_home / ".agents" / "skills" / SKILL_NAME),
            "skill_installed": installed, "restart_required": True}


def connect_pi(root=ROOT, *, home=None, python_executable=None):
    """Register a user-level stdio server without granting Pi project trust."""
    root = Path(root).expanduser().resolve()
    home = Path(home).expanduser().resolve() if home else Path.home()
    path = _client_config("pi", home)
    document = _read_json(path)
    python = str(Path(python_executable or sys.executable).expanduser().resolve())
    changed = _register(_object(document, "mcpServers"), _pi_server(python), path)
    if changed:
        _atomic_json(path, document)
    installed = _install_skill(root, home)
    return {"client": "pi", "config": str(path), "server": MCP_NAME, "configured": changed,
            "skill": str(home / ".agents" / "skills" / SKILL_NAME), "skill_installed": installed,
            "restart_required": True, "approval": "manual",
            "next": "Restart Pi. Review any project trust prompt yourself; approve Vanguard run/resume explicitly."}


def check_connection(client, root=ROOT, *, home=None, project=None, python_executable=None):
    """Inspect user registration and probe only the known local Vanguard stdio server."""
    root = Path(root).expanduser().resolve()
    home = Path(home).expanduser().resolve() if home else Path.home()
    project = Path(project or Path.cwd()).resolve()
    path = _client_config(client, home)
    python = str(Path(python_executable or sys.executable).expanduser().resolve())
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
        result["configuration"], result["approval"] = _registration(client, path, python, root)
    except (OSError, ValueError):
        result["configuration"] = "unavailable"
    if not executable:
        result["next"] = (discovery.message if discovery is not None else
                          f"Make an existing {client} executable discoverable; nothing was installed.")
    elif client == "pi" and _pi_project_mcp(project):
        result["next"] = "Review Pi project trust and the project MCP overrides in Pi before testing there."
    elif result["configuration"] != "registered":
        result["next"] = f"Review the user configuration, then run vanguard connect {client}."
    else:
        result["handshake"] = _probe_stdio(python, root)
        result["next"] = ("Restart the client and confirm Vanguard tools and approval there."
                          if result["handshake"] == "passed" else
                          "Check the local Vanguard Python environment and its clients extra (tools/bootstrap.ps1).")
    return result


def _client_config(client, home):
    variable, default, relative = {
        "codex": ("CODEX_HOME", home / ".codex", "config.toml"),
        "opencode": ("XDG_CONFIG_HOME", home / ".config", "opencode/opencode.json"),
        "pi": ("PI_CODING_AGENT_DIR", home / ".pi" / "agent", "mcp.json"),
    }[client]
    return Path(os.environ.get(variable) or default).expanduser().resolve() / relative


def _opencode_server(python, root):
    return {"type": "local", "command": [python, *SERVER_ARGS], "cwd": str(root),
            "protocol": "legacy", "codemode": False}


def _pi_server(python):
    return {"command": python, "args": SERVER_ARGS, "exposure": "direct"}


def _registration(client, path, python, root):
    if client == "codex":
        server = _object(_read_toml(path), "mcp_servers").get(MCP_NAME)
        policies = []
        matches = _codex_matches(server, {"command": python, "args": SERVER_ARGS})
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
        matches = server == _opencode_server(python, root)
        permissions = document.get("permissions", [])
        policies = ([_opencode_policy(permissions, f"{MCP_NAME}_{tool}") for tool in GATED_TOOLS]
                    if isinstance(permissions, list) else ["unknown"])
        approval = _approval_status(policies, "ask")
    else:
        server = _object(_read_json(path), "mcpServers").get(MCP_NAME)
        matches = server == _pi_server(python)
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


def _probe_stdio(python, root):
    try:
        import anyio
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
    except ImportError:
        return "unavailable"

    async def probe():
        params = StdioServerParameters(command=python, args=["-P", *SERVER_ARGS], cwd=root,
                                      env={"PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"})
        with anyio.fail_after(10), open(os.devnull, "w", encoding="utf-8") as errlog:
            async with stdio_client(params, errlog=errlog) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()
                    listing = await session.list_tools()
                    return set(GATED_TOOLS).issubset(tool.name for tool in listing.tools)

    try:
        return "passed" if anyio.run(probe) else "failed"
    except Exception:
        return "failed"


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


def _register(servers, server, path):
    if MCP_NAME in servers:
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

    harness_config = root / "harness.toml"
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
    raise FileNotFoundError("Codex CLI was not found; install it or set profiles.codex.executable in harness.toml.")


def _same_command(existing, expected):
    if not isinstance(existing, dict):
        return False
    command = existing.get("command")
    try:
        same_path = Path(command).resolve() == Path(expected["command"]).resolve()
    except (TypeError, OSError):
        same_path = command == expected["command"]
    return same_path and existing.get("args", []) == expected["args"]


def _codex_matches(server, expected):
    return (isinstance(server, dict) and _same_command(server, expected)
            and server.get("enabled", True) is True
            and not (server.keys() - {"command", "args", "enabled", "tools", "default_tools_approval_mode"}))


def _read_toml(path):
    path = Path(path)
    if not path.exists():
        return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ValueError(f"Could not read Codex config {path}: {error}") from None


def _ensure_codex_approval(path, cfg):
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
    if additions:
        path = Path(path)
        original = path.read_bytes() if path.exists() else b""
        newline = "\r\n" if b"\r\n" in original else "\n"
        candidate = original + (newline * 2 + newline.join(additions)).encode("utf-8")
        try:
            tomllib.loads(candidate.decode("utf-8"))
        except tomllib.TOMLDecodeError:
            raise ValueError(f"Could not safely add Codex approval tables to {path}; "
                             "existing settings were preserved.") from None
        _atomic_write(path, candidate)


def _install_skill(root, user_home):
    source = Path(root) / ".agents" / "skills" / SKILL_NAME
    target = Path(user_home) / ".agents" / "skills" / SKILL_NAME
    if not (source / "SKILL.md").is_file():
        raise FileNotFoundError(f"Vanguard client skill is missing: {source / 'SKILL.md'}")
    if target.exists():
        if _same_tree(source, target):
            return False
        raise FileExistsError(f"A different Vanguard skill already exists at {target}; existing files were preserved.")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, target)
    return True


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
