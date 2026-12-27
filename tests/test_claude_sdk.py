import asyncio
import os
import stat
import sys
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest

from vanguard.claude import ClaudeClient, ClaudeWorker


@pytest.fixture(autouse=True)
def offline_event_loop(monkeypatch):
    if sys.platform == "win32":
        # Fake queries use timers only. Avoid the Windows loopback self-pipe in restricted worktrees.
        class OfflineLoop(asyncio.ProactorEventLoop):
            def _make_self_pipe(self):
                self._csock = SimpleNamespace(fileno=lambda: -1)

            def _close_self_pipe(self):
                pass

            def _loop_self_reading(self, future=None):
                pass

        monkeypatch.setattr(asyncio.events, "new_event_loop", OfflineLoop)


@dataclass
class ResultMessage:
    result: str = "terminal answer"
    subtype: str = "success"
    is_error: bool = False
    usage: dict | None = None
    total_cost_usd: float | None = None


def test_planner_uses_terminal_result(tmp_path, monkeypatch):
    events = []

    async def query(*, prompt, options):
        try:
            assert options.tools == options.allowed_tools == ["Read", "Glob", "Grep"]
            assert options.permission_mode == "dontAsk"
            yield SimpleNamespace(content="intermediate text")
            yield ResultMessage()
            events.append("drained")
        finally:
            events.append("closed")

    monkeypatch.setenv("VANGUARD_TEST_KEY", "synthetic-key")
    monkeypatch.setitem(sys.modules, "claude_agent_sdk", SimpleNamespace(
        __version__="0.1.60", ClaudeAgentOptions=SimpleNamespace, ResultMessage=ResultMessage,
        query=query,
    ))
    client = ClaudeClient(tmp_path, "VANGUARD_TEST_KEY")
    message, _ = client.complete([{"role": "user", "content": "synthetic request"}])
    assert message == {"role": "assistant", "content": "terminal answer"}
    assert events == ["drained", "closed"]


def test_worker_applies_permissions_and_returns_safe_metadata(tmp_path, monkeypatch):
    decisions = []
    observed = []

    async def query(*, prompt, options):
        observed.append(options)
        async for message in prompt:
            assert message["message"]["role"] == "user"
        operations = [
            ("Write", {"file_path": str(tmp_path / "owned.txt")}),
            ("Edit", {"file_path": "src/nested.py"}),
            ("Write", {"file_path": "owned.txt.extra"}),
            ("Write", {"file_path": "src2/nested.py"}),
            ("Write", {"file_path": "src/../owned.txt"}),
            ("Write", {"file_path": "src/.git/config"}),
            ("Write", {"file_path": str(tmp_path.parent / "owned.txt")}),
            ("Write", {"file_path": "src/alias. "}),
            ("Write", {}),
            ("Write", {"file_path": "owned.txt", "other_path": "outside.txt"}),
            ("Bash", {"command": "git diff --check"}),
            ("Bash", {"command": "python -m pytest -q"}),
            ("Bash", {"command": "python -m pytest -q; git diff --check"}),
            ("Bash", {"command": "python -m pytest -q $(whoami)"}),
            ("Bash", {"command": "python -m pytest -q > log"}),
            ("Bash", {"command": "python -m pytest -q\n"}),
            ("Bash", {"command": "bash -c 'python -m pytest -q'"}),
            ("Bash", {"command": "git diff --check", "run_in_background": True}),
            ("Bash", {"command": "git diff --check", "cwd": "outside"}),
            ("Other", {}),
        ]
        for tool, tool_input in operations:
            decision = await options.can_use_tool(tool, tool_input, None)
            decisions.append(decision.behavior)
        yield ResultMessage(result="raw worker transcript", total_cost_usd=0.25, usage={
            "input_tokens": 10, "output_tokens": 0, "cache_read_input_tokens": 2,
            "cache_creation_input_tokens": True, "raw": "raw worker transcript",
        })

    monkeypatch.setenv("VANGUARD_TEST_KEY", "synthetic-key")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "synthetic-oauth")
    monkeypatch.setitem(sys.modules, "claude_agent_sdk", SimpleNamespace(
        __version__="0.1.60", ClaudeAgentOptions=SimpleNamespace, ResultMessage=ResultMessage,
        PermissionResultAllow=lambda **kw: SimpleNamespace(behavior="allow", **kw),
        PermissionResultDeny=lambda **kw: SimpleNamespace(behavior="deny", **kw),
        query=query,
    ))
    task = {
        "id": "test", "title": "Synthetic task", "prompt": "synthetic request",
        "paths": ["owned.txt", "src/"], "checks": [["python", "-m", "pytest", "-q"],
                                                   ["bash", "-c", "python -m pytest -q"]],
    }
    result = ClaudeWorker("VANGUARD_TEST_KEY")(task, tmp_path, {"spec": "Synthetic spec"})
    assert decisions == ["allow", "allow", *(["deny"] * 8), "allow", "allow", *(["deny"] * 8)]
    options, = observed
    assert options.tools == ["Read", "Glob", "Grep", "Write", "Edit", "Bash"]
    assert options.allowed_tools == ["Read", "Glob", "Grep"]
    assert options.permission_mode == "default"
    assert options.setting_sources == options.plugins == []
    assert options.mcp_servers == {}
    assert options.extra_args["strict-mcp-config"] is None
    assert options.extra_args["mcp-config"] == '{"mcpServers":{}}'
    assert options.env["ANTHROPIC_API_KEY"] == "synthetic-key"
    assert options.env["CLAUDE_CODE_OAUTH_TOKEN"] == ""
    assert result == {
        "backend": "claude", "summary": "Claude worker completed.",
        "usage": {"input_tokens": 10, "output_tokens": 0, "cached_input_tokens": 2,
                  "estimated_cost_usd": 0.25},
    }


@pytest.mark.parametrize(("scenario", "diagnostic"), [
    ("missing", "without a terminal result"),
    ("failed", "failed terminal result"),
    ("exception", "SDK query failed"),
    ("timeout", "timed out"),
])
def test_query_failure_is_safe_and_closes_stream(tmp_path, monkeypatch, scenario, diagnostic):
    events = []

    async def query(*, prompt, options):
        try:
            if scenario == "timeout":
                try:
                    await asyncio.sleep(30)
                except asyncio.CancelledError:
                    events.append("cancelled")
                    raise
            if scenario == "exception":
                raise ValueError(f"{prompt} / {options.env['ANTHROPIC_API_KEY']}")
            if scenario == "failed":
                yield ResultMessage(result="raw worker transcript", subtype="raw failure", is_error=True)
        finally:
            events.append("closed")

    monkeypatch.setenv("VANGUARD_TEST_KEY", "synthetic-key")
    monkeypatch.setitem(sys.modules, "claude_agent_sdk", SimpleNamespace(
        __version__="0.1.60", ClaudeAgentOptions=SimpleNamespace,
        ResultMessage=ResultMessage, query=query,
    ))
    client = ClaudeClient(tmp_path, "VANGUARD_TEST_KEY", timeout=0.01)
    with pytest.raises(RuntimeError, match=diagnostic) as error:
        client.complete([{"content": "synthetic request"}])
    assert not any(raw in str(error.value) for raw in (
        "synthetic request", "synthetic-key", "raw worker transcript", "raw failure",
    ))
    assert events == (["cancelled", "closed"] if scenario == "timeout" else ["closed"])


def test_refuses_missing_key_or_sdk_before_query(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "claude_agent_sdk", None)
    monkeypatch.delenv("VANGUARD_TEST_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic-fallback")
    client = ClaudeClient(tmp_path, "VANGUARD_TEST_KEY")
    with pytest.raises(RuntimeError, match="API key is missing"):
        client.complete([{"content": "synthetic request"}])
    monkeypatch.setenv("VANGUARD_TEST_KEY", "synthetic-key")
    with pytest.raises(RuntimeError, match="SDK is unavailable"):
        client.complete([{"content": "synthetic request"}])


@pytest.mark.parametrize(("version", "options_type", "diagnostic"), [
    ("0.1.59", SimpleNamespace, "at least 0.1.60"),
    ("0.1.60", lambda: None, "required isolation options"),
])
def test_refuses_sdk_without_isolation(tmp_path, monkeypatch, version, options_type, diagnostic):
    calls = []

    async def query(*, prompt, options):
        calls.append(options)
        yield ResultMessage()

    monkeypatch.setenv("VANGUARD_TEST_KEY", "synthetic-key")
    monkeypatch.setitem(sys.modules, "claude_agent_sdk", SimpleNamespace(
        __version__=version, ClaudeAgentOptions=options_type, ResultMessage=ResultMessage, query=query,
    ))
    with pytest.raises(RuntimeError, match=diagnostic):
        ClaudeClient(tmp_path, "VANGUARD_TEST_KEY").complete([{"content": "synthetic request"}])
    assert calls == []


def test_worker_denies_write_through_link(tmp_path, monkeypatch):
    worktree = tmp_path / "worktree"
    worktree.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    link = worktree / "linked"
    if sys.platform == "win32":
        import _winapi

        try:
            _winapi.CreateJunction(str(outside), str(link))
        except PermissionError:
            # The Windows sandbox may deny creation of reparse points.
            link.mkdir(exist_ok=True)
            lstat = Path.lstat

            def reparse_lstat(path):
                if path == link:
                    return SimpleNamespace(st_mode=stat.S_IFDIR,
                                           st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
                return lstat(path)

            monkeypatch.setattr(Path, "lstat", reparse_lstat)
    else:
        os.symlink(outside, link, target_is_directory=True)
    decisions = []

    async def query(*, prompt, options):
        for path in (worktree / "ordinary" / "new.py", link / "new.py"):
            answer = await options.can_use_tool("Write", {"file_path": str(path)}, None)
            decisions.append(answer.behavior)
        yield ResultMessage()

    monkeypatch.setenv("VANGUARD_TEST_KEY", "synthetic-key")
    monkeypatch.setitem(sys.modules, "claude_agent_sdk", SimpleNamespace(
        __version__="0.1.60", ClaudeAgentOptions=SimpleNamespace, ResultMessage=ResultMessage,
        PermissionResultAllow=lambda **kw: SimpleNamespace(behavior="allow", **kw),
        PermissionResultDeny=lambda **kw: SimpleNamespace(behavior="deny", **kw),
        query=query,
    ))
    try:
        ClaudeWorker("VANGUARD_TEST_KEY")(
            {"paths": ["linked/", "ordinary/"], "checks": []}, worktree, {"spec": "Synthetic spec"},
        )
        assert decisions == ["allow", "deny"]
    finally:
        if sys.platform == "win32":
            link.rmdir()
