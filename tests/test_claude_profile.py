import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_claude_sdk import offline_event_loop as offline_event_loop
from vanguard import cli
from vanguard.launcher import create_project


KEY_NAME = "VANGUARD_TEST_CLAUDE_KEY"
KEY = "synthetic-claude-credential"
PROMPT = "synthetic-input-marker"
TRANSCRIPT = "synthetic-transcript-marker"
PLAN = {
    "version": 1, "name": "Claude offline", "spec": "Synthetic spec",
    "tasks": [{"id": "result", "title": "Result", "prompt": PROMPT,
               "paths": ["result.txt"], "checks": [["git", "diff", "--check"]]}],
    "integration_checks": [["git", "diff", "--check"]],
}


class ResultMessage(SimpleNamespace):
    def __init__(self, result):
        super().__init__(result=result, subtype="success", is_error=False,
                         usage={"input_tokens": 10, "output_tokens": 2, "raw": TRANSCRIPT},
                         total_cost_usd=0.25)


@pytest.fixture
def fake_sdk(monkeypatch):
    sdk = SimpleNamespace(
        __version__="0.1.60", ClaudeAgentOptions=SimpleNamespace, ResultMessage=ResultMessage,
        PermissionResultAllow=SimpleNamespace, PermissionResultDeny=SimpleNamespace,
    )
    monkeypatch.setitem(sys.modules, "claude_agent_sdk", sdk)
    monkeypatch.setenv(KEY_NAME, KEY)
    return sdk


def test_cli_plan_explicitly_selects_claude(tmp_path, monkeypatch, fake_sdk, capsys):
    request = tmp_path / "request.txt"
    request.write_text(PROMPT, encoding="utf-8")
    output = tmp_path / "plan.json"
    monkeypatch.setattr(cli, "git", lambda *args: "")

    async def query(*, prompt, options):
        assert PROMPT in prompt
        assert options.env["ANTHROPIC_API_KEY"] == KEY
        assert options.tools == options.allowed_tools == ["Read", "Glob", "Grep"]
        yield SimpleNamespace(content=TRANSCRIPT)
        yield ResultMessage(json.dumps(PLAN))

    fake_sdk.query = query
    assert cli.main(["plan", "--repo", str(tmp_path), "--request-file", str(request),
                     "--out", str(output), "--profile", "claude", "--key-env", KEY_NAME]) == 0
    assert json.loads(output.read_text(encoding="utf-8"))["name"] == PLAN["name"]
    displayed = capsys.readouterr()
    assert all(marker not in displayed.out + displayed.err for marker in (KEY, PROMPT, TRANSCRIPT))


@pytest.mark.parametrize("p1", ["0", "1"])
def test_cli_runs_claude_worker(tmp_path, monkeypatch, fake_sdk, p1, capsys):
    repo = create_project(tmp_path / "repo")
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(PLAN), encoding="utf-8")
    directory = tmp_path / "run"
    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", p1)
    queries = []

    async def query(*, prompt, options):
        queries.append(options.model)
        async for message in prompt:
            assert PROMPT in message["message"]["content"]
        allowed = await options.can_use_tool("Write", {"file_path": "result.txt"}, None)
        denied = await options.can_use_tool("Write", {"file_path": "other.txt"}, None)
        assert allowed.updated_input == {"file_path": "result.txt"}
        assert "outside" in denied.message
        (Path(options.cwd) / "result.txt").write_text("ready", encoding="utf-8")
        yield ResultMessage(TRANSCRIPT)

    fake_sdk.query = query
    assert cli.main(["run", str(plan), "--repo", str(repo), "--run-dir", str(directory),
                     "--profile", "claude", "--key-env", KEY_NAME, "--model", "offline-model"]) == 0
    assert queries == ["offline-model"]
    runtime = json.loads((directory / "runtime.json").read_text(encoding="utf-8"))
    assert runtime["selected"]["profile"] == "claude"
    assert runtime["selected"]["key_env"] == KEY_NAME
    usage = {"input_tokens": 10, "output_tokens": 2, "estimated_cost_usd": 0.25}
    evidence_path = directory / "evidence/result-1.json"
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    assert evidence["worker"]["usage"] == usage
    capsys.readouterr()
    assert cli.main(["usage", str(directory)]) == 0
    displayed = capsys.readouterr()
    report = json.loads(displayed.out)
    assert report["claude_sdk_usage"] == {"worker_runs": 1, **usage,
                                          "cached_input_tokens": None,
                                          "cache_creation_input_tokens": None}
    assert report["tasks"]["result"]["claude_sdk_usage"] == report["claude_sdk_usage"]
    if p1 == "1":
        assert report["dispatch_cost"]["known_usd"] is None
        assert report["dispatch_cost"]["unknown_calls"] == 1
    assert cli.main(["evidence", str(directory), "--task", "result", "--attempt", "1"]) == 0
    evidence_display = capsys.readouterr()
    manifest, = json.loads(evidence_display.out)["manifests"]
    assert manifest.get("claude_sdk_usage") == report["claude_sdk_usage"]
    saved = "".join(path.read_text(encoding="utf-8") for path in [
        evidence_path, directory / "state.json", directory / "runtime.json",
        *directory.glob("dispatch.jsonl"), *directory.glob("evaluation/**/*.json"),
    ])
    metadata = displayed.out + displayed.err + evidence_display.out + evidence_display.err + saved
    assert all(marker not in metadata for marker in (KEY, PROMPT, TRANSCRIPT))


def test_cli_resumes_saved_claude_after_timeout(tmp_path, monkeypatch, fake_sdk, capsys):
    repo = create_project(tmp_path / "repo")
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(PLAN), encoding="utf-8")
    directory = tmp_path / "run"
    config = tmp_path / "harness.toml"
    config.write_text(f'[profiles.offline]\nbackend = "claude"\nkey_env = "{KEY_NAME}"\n'
                      'worker_timeout = 0.01\nmodel = "offline-model"\n', encoding="utf-8")
    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "1")
    closed = []

    async def times_out(*, prompt, options):
        try:
            await asyncio.sleep(0.5)
            yield ResultMessage(TRANSCRIPT)
        finally:
            closed.append(True)

    fake_sdk.query = times_out
    prefix = ["--config", str(config)]
    assert cli.main(prefix + ["run", str(plan), "--repo", str(repo), "--run-dir", str(directory),
                              "--profile", "offline"]) == 1
    assert closed == [True]
    state = json.loads((directory / "state.json").read_text(encoding="utf-8"))
    assert state["tasks"]["result"]["error"] == "Claude query timed out."

    async def succeeds(*, prompt, options):
        assert options.model == "offline-model"
        assert options.env["ANTHROPIC_API_KEY"] == KEY
        yield ResultMessage(TRANSCRIPT)

    fake_sdk.query = succeeds
    config.write_text('default_profile = "lmstudio"\n[profiles.lmstudio]\nbackend = "local"\n',
                      encoding="utf-8")
    assert cli.main(prefix + ["resume", str(directory), "--retry-failed"]) == 0
    runtime = json.loads((directory / "runtime.json").read_text(encoding="utf-8"))
    assert runtime["selected"]["profile"] == "offline"
    envelope = json.loads((directory / "envelope.json").read_text(encoding="utf-8"))
    assert envelope["tasks"]["result"]["budgets"]["worker_timeout_seconds"] == 0.01
    displayed = capsys.readouterr()
    assert all(marker not in displayed.out + displayed.err for marker in (KEY, PROMPT, TRANSCRIPT))


def test_doctor_reports_claude_setup_without_loading_sdk(tmp_path, monkeypatch, capsys):
    config = tmp_path / "harness.toml"
    config.write_text(f'[profiles.claude]\nbackend = "claude"\nkey_env = "{KEY_NAME}"\n'
                      '[profiles.hermes]\nbackend = "hermes"\nexecutable = "unused"\n',
                      encoding="utf-8")
    monkeypatch.setitem(sys.modules, "claude_agent_sdk", None)
    monkeypatch.setenv(KEY_NAME, KEY)
    monkeypatch.setattr(cli.ChatClient, "models", lambda self: [])
    monkeypatch.setattr(cli, "installed", lambda name: None)
    assert cli.main(["--config", str(config), "doctor"]) == 0
    displayed = capsys.readouterr()
    report = json.loads(displayed.out)
    assert report.get("claude_sdk") == {
        "version": None, "profiles": {"claude": {"key_env": KEY_NAME, "key_env_present": True}},
    }
    assert KEY not in displayed.out + displayed.err


def test_missing_sdk_only_affects_explicit_claude(tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "claude_agent_sdk", None)
    monkeypatch.setenv(KEY_NAME, KEY)
    monkeypatch.setattr(cli, "git", lambda *args: "")
    monkeypatch.setattr(cli.HermesClient, "complete",
                        lambda self, messages: ({"content": json.dumps(PLAN)}, {}))
    request = tmp_path / "request.txt"
    request.write_text(PROMPT, encoding="utf-8")
    args = ["plan", "--repo", str(tmp_path), "--request-file", str(request), "--out"]
    assert cli.main(args + [str(tmp_path / "default.json")]) == 0
    no_sdk = tmp_path / "claude.json"
    assert cli.main(args + [str(no_sdk), "--profile", "claude", "--key-env", KEY_NAME]) == 1
    assert not no_sdk.exists()
    displayed = capsys.readouterr()
    assert "Claude Agent SDK is unavailable" in displayed.err
    assert all(marker not in displayed.out + displayed.err for marker in (KEY, PROMPT, TRANSCRIPT))


def test_claude_cannot_be_implicit_default(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "git", lambda *args: "")
    config = tmp_path / "harness.toml"
    config.write_text('default_profile = "claude"\n[profiles.claude]\nbackend = "claude"\n',
                      encoding="utf-8")
    request = tmp_path / "request.txt"
    request.write_text(PROMPT, encoding="utf-8")
    assert cli.main(["--config", str(config), "plan", "--repo", str(tmp_path),
                     "--request-file", str(request), "--out", str(tmp_path / "plan.json")]) == 1
    assert "Select a Claude profile explicitly" in capsys.readouterr().err


def test_resume_preserves_legacy_profile_rules(tmp_path, monkeypatch, capsys):
    (tmp_path / "plan.json").write_text(json.dumps(PLAN), encoding="utf-8")
    (tmp_path / "state.json").write_text(json.dumps({"repo": str(tmp_path)}), encoding="utf-8")
    runtime = tmp_path / "runtime.json"
    monkeypatch.setitem(sys.modules, "claude_agent_sdk", None)
    observed = []

    def orchestrator(*args, runtime, **kwargs):
        observed.append(runtime["selected"]["backend"])
        return SimpleNamespace(execute=lambda: {"status": "complete", "integration_branch": None,
                                               "integration_path": None, "tasks": {}})

    monkeypatch.setattr(cli, "Orchestrator", orchestrator)
    argv = ["resume", str(tmp_path)]
    assert cli.main(argv) == 1
    assert "Specify --profile explicitly" in capsys.readouterr().err
    assert cli.main(argv + ["--profile", "lmstudio"]) == 0
    runtime.write_text('{"selected": {"backend": "local"}}', encoding="utf-8")
    assert cli.main(argv) == 0
    assert observed == ["local", "local"]
