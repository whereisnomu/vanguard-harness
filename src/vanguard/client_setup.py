"""Connect supported chat clients to the local, persistent Vanguard runtime."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

from .cli import ROOT

SKILL_NAME = "vanguard-orchestrator"
MCP_NAME = "vanguard"
GATED_TOOLS = ("vanguard_run_task", "vanguard_resume_task")


def connect_codex(root=ROOT, *, home=None, config_dir=None, executable=None,
                  python_executable=None, runner=None):
    """Register Vanguard in Codex, require confirmation for run/resume, and install its skill."""
    root = Path(root).expanduser().resolve()
    user_home = Path(home).expanduser().resolve() if home else Path.home()
    codex_dir = Path(config_dir).expanduser().resolve() if config_dir else (
        Path(os.environ.get("CODEX_HOME", user_home / ".codex")).expanduser().resolve()
    )
    config_path = codex_dir / "config.toml"
    python = _mcp_python_executable(python_executable)
    expected = {"command": python, "args": ["-m", "vanguard.mcp_server"]}
    cfg = _read_toml(config_path)
    existing = cfg.get("mcp_servers", {}).get(MCP_NAME)
    changed = False

    if existing is not None:
        if not _same_command(existing, expected):
            raise ValueError(f"Codex MCP server '{MCP_NAME}' is already configured differently in {config_path}; "
                             "existing settings were preserved.")
    else:
        codex = _codex_executable(root, executable)
        run = runner or subprocess.run
        process_env = dict(os.environ)
        process_env["CODEX_HOME"] = str(codex_dir)
        result = run([codex, "mcp", "add", MCP_NAME, "--", python, *expected["args"]], cwd=root,
                     env=process_env, capture_output=True, text=True, timeout=60, check=False)
        if result.returncode:
            detail = (result.stderr or result.stdout or "").strip()
            raise RuntimeError(f"Codex could not register Vanguard MCP: {detail or result.returncode}")
        cfg = _read_toml(config_path)
        existing = cfg.get("mcp_servers", {}).get(MCP_NAME)
        if existing is None or not _same_command(existing, expected):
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
    config_home = Path(os.environ.get("XDG_CONFIG_HOME", user_home / ".config")).expanduser().resolve()
    config_dir = config_home / "opencode"
    config_path = config_dir / "opencode.json"
    jsonc_path = config_dir / "opencode.jsonc"
    if jsonc_path.exists():
        raise ValueError(f"Found {jsonc_path}. It is JSONC, so Vanguard leaves it untouched. "
                         "Add the generated server block from docs/CLIENT-CONNECTIONS.md manually, "
                         "or migrate the file to valid JSON first.")

    config_dir.mkdir(parents=True, exist_ok=True)
    try:
        document = json.loads(config_path.read_text(encoding="utf-8")) if config_path.exists() else {}
    except json.JSONDecodeError as error:
        raise ValueError(f"OpenCode config is not valid JSON: {config_path}: {error}") from None
    if not isinstance(document, dict):
        raise ValueError(f"OpenCode configuration root must be an object: {config_path}")

    python = _mcp_python_executable(python_executable)
    server = {"type": "local", "command": [python, "-m", "vanguard.mcp_server"],
              "cwd": str(root), "protocol": "legacy", "codemode": False}
    mcp = document.setdefault("mcp", {})
    servers = mcp.setdefault("servers", {})
    if not isinstance(servers, dict):
        raise ValueError("OpenCode mcp.servers must be an object")
    existing = servers.get(MCP_NAME)
    if existing is not None and existing != server:
        raise ValueError(f"OpenCode MCP server '{MCP_NAME}' is already configured differently in {config_path}; "
                         "existing settings were preserved.")
    changed = existing is None
    servers[MCP_NAME] = server

    permissions = document.setdefault("permissions", [])
    if not isinstance(permissions, list):
        raise ValueError("OpenCode permissions must be an array")
    for tool in GATED_TOOLS:
        action = f"{MCP_NAME}_{tool}"
        matching = [row for row in permissions if isinstance(row, dict)
                    and row.get("action") == action and row.get("resource") == "*"]
        if matching and any(row.get("effect") != "ask" for row in matching):
            raise ValueError(f"OpenCode permission for {action} is not 'ask'; existing settings were preserved.")
        if not matching:
            permissions.append({"action": action, "resource": "*", "effect": "ask"})
            changed = True

    if changed or not config_path.exists():
        _atomic_json(config_path, document)
    installed = _install_skill(root, user_home)
    return {"client": "opencode", "config": str(config_path), "server": MCP_NAME,
            "configured": changed, "skill": str(user_home / ".agents" / "skills" / SKILL_NAME),
            "skill_installed": installed, "restart_required": True}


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


def _mcp_python_executable(python_executable=None):
    """Use pythonw for Windows MCP clients so stdio servers do not open a console."""
    candidate = Path(python_executable or sys.executable).expanduser().resolve()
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
        same_path = Path(command).resolve() == Path(expected["command"]).resolve()
    except (TypeError, OSError):
        same_path = command == expected["command"]
    return same_path and existing.get("args", []) == expected["args"]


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
    additions = []
    for tool in GATED_TOOLS:
        policy = server.get("tools", {}).get(tool, {}).get("approval_mode")
        if policy is not None and policy != "prompt":
            raise ValueError(f"Codex approval for {MCP_NAME}.{tool} is '{policy}', expected 'prompt'; "
                             "existing settings were preserved.")
        if policy is None:
            additions.extend([f"[mcp_servers.{MCP_NAME}.tools.{tool}]", 'approval_mode = "prompt"', ""])
    if additions:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        original = path.read_text(encoding="utf-8") if path.exists() else ""
        with path.open("a", encoding="utf-8", newline="\n") as target:
            if original and not original.endswith("\n"):
                target.write("\n")
            if original and not original.endswith("\n\n"):
                target.write("\n")
            target.write("\n".join(additions))
        _read_toml(path)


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
    path = Path(path)
    payload = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
