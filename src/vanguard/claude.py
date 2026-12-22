"""Optional Claude Agent SDK adapters."""

import asyncio
import importlib
import json
import math
import os
import re
import shlex
import stat
import tempfile
from contextlib import aclosing
from pathlib import Path, PureWindowsPath

from .agents import messages_for
from .contracts import owns
from .process import python_executable
from .profiles import ClaudeTransport, claude_transport

_READ_TOOLS = ("Read", "Glob", "Grep")
_WRITE_FIELDS = {
    "Write": {"file_path", "content"},
    "Edit": {"file_path", "old_string", "new_string", "replace_all"},
}
_BASH_FIELDS = {"command", "description", "timeout", "run_in_background", "dangerouslyDisableSandbox"}
_GATED_TOOLS = (*_WRITE_FIELDS, "Bash")
_BASH_WORD = r"""(?:[A-Za-z0-9_./:+,@-]+|'[A-Za-z0-9_./:+,@ \\-]+'|"[A-Za-z0-9_./:+,@ -]+")"""
_BASH_COMMAND = re.compile(rf"{_BASH_WORD}(?: +{_BASH_WORD})*")
_WRAPPERS = {
    "bash", "sh", "dash", "zsh", "fish", "ksh", "cmd", "powershell", "pwsh", "wsl",
    "env", "sudo", "su", "doas", "runas", "command", "builtin", "exec", "eval",
    "source", ".", "time", "timeout", "nohup", "nice", "xargs",
    "if", "then", "else", "elif", "fi", "case", "esac", "for", "while", "until",
    "do", "done", "function", "select", "coproc",
}


def _sdk():
    try:
        sdk = importlib.import_module("claude_agent_sdk")
    except ImportError:
        raise RuntimeError("Claude Agent SDK is unavailable. Install the optional Claude dependency.") from None
    version = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", getattr(sdk, "__version__", ""))
    if not version or tuple(map(int, version.groups())) < (0, 1, 60):
        raise RuntimeError("Claude requires a stable Agent SDK version of at least 0.1.60.")
    return sdk


async def _result(sdk, prompt, options, timeout):
    result = None
    async with aclosing(sdk.query(prompt=prompt, options=options)) as stream:
        async with asyncio.timeout(timeout):
            async for message in stream:
                if isinstance(message, sdk.ResultMessage):
                    result = message
    return result


_EXECUTION_ENV = {
    "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC",
    "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL",
}


def _sdk_env(route, config, key):
    # The SDK overlays options.env on the parent environment. Blank ambient entries
    # by name so custom credential names cannot survive the merge.
    env = {name: "" for name in os.environ
           if name.upper() not in _EXECUTION_ENV or name.upper() == route.key_env.upper()}
    env.update({
        "ANTHROPIC_API_KEY": key if route.kind == "direct" else "",
        "ANTHROPIC_AUTH_TOKEN": key if route.kind == "fcc" else "",
        "ANTHROPIC_BASE_URL": route.base_url,
        "CLAUDE_CONFIG_DIR": config,
        "CLAUDE_CODE_OAUTH_TOKEN": "",
        "CLAUDE_CODE_USE_BEDROCK": "0",
        "CLAUDE_CODE_USE_VERTEX": "0",
        "CLAUDE_CODE_USE_FOUNDRY": "0",
    })
    return env


def _invoke(prompt, cwd, route, model, timeout, policy=None):
    key = os.environ.get(route.key_env, "")
    if route.kind == "direct" and not key.strip():
        raise RuntimeError("Claude API key is missing from the environment variable configured for this profile.")
    sdk = _sdk()
    with tempfile.TemporaryDirectory(prefix="vanguard-claude-") as config:
        try:
            worker_options = {}
            if policy:
                # An ask rule routes even otherwise auto-approved Bash commands to the callback.
                worker_options = {
                    "can_use_tool": policy.callback(sdk),
                    "settings": json.dumps({"permissions": {"ask": list(_GATED_TOOLS)}}),
                }
            options = sdk.ClaudeAgentOptions(
                cwd=str(cwd), model=model, max_turns=24 if policy else 8,
                tools=list(_READ_TOOLS + (_GATED_TOOLS if policy else ())),
                allowed_tools=list(_READ_TOOLS),
                permission_mode="default" if policy else "dontAsk",
                setting_sources=[], mcp_servers={}, plugins=[],
                extra_args={"bare": None, "no-session-persistence": None,
                            "strict-mcp-config": None, "mcp-config": '{"mcpServers":{}}'},
                env=_sdk_env(route, config, key if key.strip() else ""),
                stderr=lambda _: None,
                **worker_options,
            )
        except (AttributeError, TypeError, ValueError):
            raise RuntimeError("Claude Agent SDK does not support the required isolation options.") from None

        try:
            result = asyncio.run(_result(sdk, _stream_prompt(prompt) if policy else prompt, options, timeout))
        except TimeoutError:
            raise RuntimeError("Claude query timed out.") from None
        except Exception:
            raise RuntimeError("Claude Agent SDK query failed.") from None

    if result is None:
        raise RuntimeError("Claude query ended without a terminal result.")
    if result.is_error or result.subtype != "success":
        raise RuntimeError("Claude query returned a failed terminal result.")
    return result


class ClaudeClient:
    def __init__(self, cwd, api_key_env, model=None, timeout=300, *, transport: ClaudeTransport | None = None):
        self.cwd = Path(cwd)
        self.transport = transport or claude_transport({"key_env": api_key_env})
        self.model, self.timeout = model, timeout

    def complete(self, messages, tools=None):
        if tools:
            raise ValueError("Claude planning client does not expose API tool schemas.")
        prompt = "\n\n".join(message["content"] for message in messages)
        result = _invoke(prompt, self.cwd, self.transport, self.model, self.timeout)
        if not isinstance(result.result, str) or not result.result.strip():
            raise RuntimeError("Claude planner returned an empty terminal result.")
        return {"role": "assistant", "content": result.result}, _usage(result)


async def _stream_prompt(prompt):
    # The SDK requires streaming input for permission callbacks.
    yield {"type": "user", "message": {"role": "user", "content": prompt},
           "parent_tool_use_id": None, "session_id": ""}


def _usage(result):
    usage = {}
    raw = result.usage
    if isinstance(raw, dict):
        for sdk_name, field in (
            ("input_tokens", "input_tokens"), ("output_tokens", "output_tokens"),
            ("cache_read_input_tokens", "cached_input_tokens"),
            ("cache_creation_input_tokens", "cache_creation_input_tokens"),
        ):
            value = raw.get(sdk_name)
            if type(value) is int and 0 <= value <= 2**53 - 1:
                usage[field] = value
    cost = result.total_cost_usd
    if type(cost) in (int, float) and 0 <= cost <= 2**53 - 1 and math.isfinite(cost):
        usage["estimated_cost_usd"] = cost
    return usage


class _WorkerPermissions:
    def __init__(self, directory, task):
        self.root = directory
        self.paths = tuple(task["paths"])
        self.checks = {tuple(python_executable() if arg == "{python}" else arg for arg in argv)
                       for argv in task["checks"]}
        self.checks.add(("git", "diff", "--check"))

    def _may_write(self, value):
        if not isinstance(value, str) or not value or any(ord(char) < 32 for char in value):
            return False
        path = Path(value)
        if path.anchor and not path.is_absolute():
            return False
        raw_parts = re.split(r"[/\\]", value[len(path.anchor):])
        if any(part in ("", ".", "..") or part.rstrip(" .") != part or part.casefold() == ".git"
               or any(char in part for char in ':*?[]<>"|~')
               or PureWindowsPath(part).is_reserved() for part in raw_parts):
            return False
        try:
            path = (self.root / path).relative_to(self.root)
            if not owns(path.as_posix(), self.paths):
                return False
            current = self.root
            for part in path.parts:
                current /= part
                try:
                    info = current.lstat()
                except FileNotFoundError:
                    continue
                if (stat.S_ISLNK(info.st_mode)
                        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                        or (stat.S_ISREG(info.st_mode) and info.st_nlink > 1)):
                    return False
            return current.resolve().is_relative_to(self.root)
        except (ValueError, OSError, RuntimeError):
            return False

    def _may_run(self, data):
        command = data.get("command")
        if (not data.keys() <= _BASH_FIELDS
                or not isinstance(command, str) or not _BASH_COMMAND.fullmatch(command)
                or data.get("run_in_background", False) is not False
                or data.get("dangerouslyDisableSandbox", False) is not False):
            return False
        argv = tuple(shlex.split(command))
        executable = PureWindowsPath(argv[0])
        return (executable.stem.casefold() not in _WRAPPERS
                and executable.name.casefold() not in _WRAPPERS
                and argv[0][0] not in "-=+@" and argv in self.checks)

    def callback(self, sdk):
        allow, deny = sdk.PermissionResultAllow, sdk.PermissionResultDeny

        async def can_use_tool(name, data, context):
            if name in _READ_TOOLS:
                return allow(updated_input=data)
            if isinstance(data, dict):
                if (name in _WRITE_FIELDS and data.keys() <= _WRITE_FIELDS[name]
                        and self._may_write(data.get("file_path"))):
                    return allow(updated_input=data)
                if name == "Bash" and self._may_run(data):
                    return allow(updated_input=data)
            return deny(message="Tool request is outside the approved task scope.")

        return can_use_tool


class ClaudeWorker:
    def __init__(self, api_key_env, model=None, timeout=900, *, transport: ClaudeTransport | None = None):
        self.transport = transport or claude_transport({"key_env": api_key_env})
        self.model, self.timeout = model, timeout

    def __call__(self, task, directory, context):
        directory = Path(directory).resolve()
        policy = _WorkerPermissions(directory, task)
        messages = messages_for(task, directory, context, backend="claude")
        prompt = "\n\n".join(message["content"] for message in messages)
        prompt += ("\nUse only the declared paths. Run only these approved argv checks:\n"
                   + json.dumps(sorted(policy.checks))
                   + "\nThe outer controller owns Git commits and integration.")
        result = _invoke(prompt, directory, self.transport, self.model, self.timeout, policy)
        return {"summary": "Claude worker completed.", "backend": "claude", "usage": _usage(result)}
