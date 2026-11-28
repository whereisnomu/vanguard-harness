"""Project-scoped CLI-Hub adapter for CLI-Anything."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from .process import git


HUB_PACKAGE = "cli-anything-hub"
HUB_VERSION = "0.4.1"
SAFE_COMMANDS = {"list", "search", "info", "can", "matrix", "doctor"}
CHANGING_COMMANDS = {"install", "uninstall", "update", "launch", "previews"}


def _project_root(path):
    candidate = Path(path).expanduser().resolve()
    if not candidate.is_dir():
        raise ValueError(f"Project directory does not exist: {candidate}")
    root = Path(git(candidate, "rev-parse", "--show-toplevel")).resolve()
    return root


def _environment(root):
    return root / ".vanguard" / "tools" / "cli-anything"


def _entrypoint(environment):
    directory = "Scripts" if os.name == "nt" else "bin"
    executable = "cli-hub.exe" if os.name == "nt" else "cli-hub"
    return environment / directory / executable


def _python(environment):
    return environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _details(root):
    environment = _environment(root)
    hub = _entrypoint(environment)
    python = _python(environment)
    version = None
    if python.is_file():
        result = subprocess.run(
            [str(python), "-c", "import importlib.metadata as m; print(m.version('cli-anything-hub'))"],
            capture_output=True, text=True, timeout=10, check=False,
        )
        if result.returncode == 0:
            version = result.stdout.strip()
    return {"project": str(root), "environment": str(environment), "hub": str(hub),
            "installed": bool(hub.is_file() and version), "version": version,
            "pinned_version": HUB_VERSION, "analytics_disabled": True}


def _sync(root, harness_root):
    integration = harness_root / "integrations" / "cli-anything"
    if not (integration / "pyproject.toml").is_file() or not (integration / "uv.lock").is_file():
        raise ValueError("CLI-Anything integration files are missing; use a complete Vanguard installation")
    uv = shutil.which("uv")
    if not uv:
        raise ValueError("CLI-Anything requires uv on PATH; install uv before using this integration")
    environment = _environment(root)
    environment.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.update({"UV_PROJECT_ENVIRONMENT": str(environment), "CLI_HUB_NO_ANALYTICS": "1",
                "UV_NO_PROGRESS": "1"})
    result = subprocess.run(
        [uv, "sync", "--project", str(integration), "--locked", "--no-dev", "--python", sys.executable],
        cwd=integration, env=env, timeout=600, check=False,
    )
    if result.returncode:
        raise ValueError(f"Pinned CLI-Hub setup failed with exit code {result.returncode}")
    details = _details(root)
    if not details["installed"] or details["version"] != HUB_VERSION:
        raise ValueError("CLI-Hub setup did not produce the pinned installed version")
    return details


def _usage():
    return ("Usage: vanguard anything [--repo PATH] [--approve] <setup|doctor|cli-hub command>\n"
            "Examples: vanguard anything search blender --json\n"
            "          vanguard anything --approve install gimp\n"
            "          vanguard anything --repo . --approve matrix install video-creation "
            "--capability text.transcribe")


def catalog_read(repo_path, harness_root, action, query=""):
    """Query the CLI-Hub catalog through a bounded, read-only agent tool."""
    supported = {"list", "search", "info", "can", "matrix-list", "matrix-search", "matrix-info",
                 "matrix-preflight"}
    if action not in supported:
        raise ValueError("CLI-Hub catalog tool supports read-only list, search, info, can and matrix preflight")
    needs_query = action in {"search", "info", "can", "matrix-search", "matrix-info", "matrix-preflight"}
    if action == "list" and query and (not isinstance(query, str) or len(query) > 100):
        raise ValueError("CLI-Hub category filter must be a short text value")
    if needs_query and (not isinstance(query, str) or not query.strip() or len(query) > 300):
        raise ValueError("A short search term or exact CLI/matrix name is required")
    root = _project_root(repo_path)
    try:
        details = _details(root)
        if not details["installed"] or details["version"] != HUB_VERSION:
            details = _sync(root, Path(harness_root).resolve())
        command = [str(Path(details["hub"]))]
        if action.startswith("matrix-"):
            command.extend(["matrix", action.removeprefix("matrix-")])
        else:
            command.append(action)
        if needs_query:
            command.append(query.strip())
        elif action == "list" and query:
            command.extend(["-c", query.strip()])
        if action in {"list", "search", "matrix-list", "matrix-search", "matrix-info", "matrix-preflight"}:
            command.append("--json")
        env = dict(os.environ)
        env["CLI_HUB_NO_ANALYTICS"] = "1"
        result = subprocess.run(command, cwd=root, env=env, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=90, check=False)
    except subprocess.TimeoutExpired:
        raise ValueError("Pinned CLI-Hub setup or catalog lookup exceeded its time limit") from None
    output = result.stdout.strip()
    truncated = len(output) > 16000
    if truncated:
        output = output[:16000] + "\n[CLI-Hub output truncated at 16 KiB]"
    return {"action": action, "exit_code": result.returncode, "output": output,
            "source_is_untrusted_data": True, "truncated": truncated}


def _needs_approval(arguments):
    command = arguments[0].casefold()
    if command in CHANGING_COMMANDS:
        return True
    if command == "matrix" and len(arguments) > 1:
        return arguments[1].casefold() not in {"list", "search", "info", "preflight", "doctor"}
    return command not in SAFE_COMMANDS and command not in {"--help", "-h"}


def run_cli_anything(repo_path, harness_root, arguments, approved=False):
    """Run the pinned Hub in the project's ignored, dedicated virtual environment."""
    root = _project_root(repo_path)
    args = list(arguments)
    if args and args[0] == "--":
        args = args[1:]
    if not args or args[0] in {"--help", "-h"}:
        print(_usage())
        return 0
    command = args[0].casefold()
    if command == "doctor":
        details = _details(root)
        print(json.dumps(details, ensure_ascii=False, indent=2))
        return 0 if details["installed"] else 1
    if command == "setup":
        print(json.dumps(_sync(root, Path(harness_root).resolve()), ensure_ascii=False, indent=2))
        return 0
    if _needs_approval(args) and not approved:
        raise ValueError("This CLI-Hub command changes or launches software. Add --approve only when "
                         "the exact package/action is named in the user-approved Vanguard task.")
    details = _details(root)
    if not details["installed"] or details["version"] != HUB_VERSION:
        details = _sync(root, Path(harness_root).resolve())
    hub = Path(details["hub"])
    env = dict(os.environ)
    env["CLI_HUB_NO_ANALYTICS"] = "1"
    return subprocess.run([str(hub), *args], cwd=root, env=env, check=False).returncode
