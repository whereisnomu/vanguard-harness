import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_claude_sdk import offline_event_loop as offline_event_loop
from vanguard import cli
from vanguard.agents import ChatClient
from vanguard.launcher import create_project


KEY_NAME = "VANGUARD_TEST_CLAUDE_KEY"
KEY = "synthetic-claude-credential"
PROMPT = "synthetic-input-marker"
TRANSCRIPT = "synthetic-transcript-marker"
PLAN = {
    "version": 1, "name": "Claude offline", "spec": "Synthetic spec",
    "tasks": [{"id": "result", "title": "Result", "prompt": PROMPT,
               "paths": ["result.txt"], "checks": [["git", "diff", "--check"]],
               "classification": {"intent": "implement", "domain": "software",
                                  "rationale": "Implement the requested result", "confidence": 0.9,
                                  "tools": [], "unavailable": []}}],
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
    ambient = {
        "ANTHROPIC_API_KEY": "synthetic-direct-key",
        "ANTHROPIC_AUTH_TOKEN": "synthetic-ambient-token",
        "ANTHROPIC_BASE_URL": "https://example.invalid",
        "ANTHROPIC_MODEL": "ambient-model",
        "CLAUDE_CODE_OAUTH_TOKEN": "synthetic-oauth",
        "AWS_SESSION_TOKEN": "synthetic-aws",
        "GOOGLE_APPLICATION_CREDENTIALS": "synthetic-gcp",
        "HTTPS_PROXY": "http://example.invalid",
    }
    for name, value in ambient.items():
        monkeypatch.setenv(name, value)
    observed = []

    async def query(*, prompt, options):
        assert PROMPT in prompt
        assert options.tools == options.allowed_tools == ["Read", "Glob", "Grep"]
        observed.append(options)
        yield SimpleNamespace(content=TRANSCRIPT)
        yield ResultMessage(json.dumps(PLAN))

    fake_sdk.query = query
    assert cli.main(["plan", "--repo", str(tmp_path), "--request-file", str(request),
                     "--out", str(output), "--profile", "claude", "--key-env", KEY_NAME,
                     "--model", "upstream/model:exact"]) == 0
    options, = observed
    assert options.env["ANTHROPIC_BASE_URL"] == "http://127.0.0.1:8082"
    assert options.env["ANTHROPIC_AUTH_TOKEN"] == KEY
    assert options.model == "upstream/model:exact"
    assert options.mcp_servers == {}
    effective = {**os.environ, **options.env}
    for name in ambient.keys() - {"ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN"}:
        assert not effective.get(name)
    assert not effective.get(KEY_NAME)
    assert all(os.environ[name] == value for name, value in ambient.items())
    assert os.environ[KEY_NAME] == KEY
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
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    queries = []

    async def query(*, prompt, options):
        queries.append((options.model, options.env["ANTHROPIC_BASE_URL"],
                        options.env["ANTHROPIC_AUTH_TOKEN"], options.env["ANTHROPIC_API_KEY"]))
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
                     "--profile", "claude", "--model", "upstream/offline-model"]) == 0
    assert queries == [("upstream/offline-model", "http://127.0.0.1:8082", "", "")]
    runtime = json.loads((directory / "runtime.json").read_text(encoding="utf-8"))
    assert runtime["selected"]["profile"] == "claude"
    assert runtime["selected"]["key_env"] == "ANTHROPIC_AUTH_TOKEN"
    assert runtime["selected"]["transport"] == "fcc"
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


@pytest.mark.parametrize("transport", ["fcc", "legacy"])
def test_cli_resumes_saved_claude_after_timeout(tmp_path, monkeypatch, fake_sdk, capsys, transport):
    repo = create_project(tmp_path / "repo")
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(PLAN), encoding="utf-8")
    directory = tmp_path / "run"
    config = tmp_path / "harness.toml"
    route = 'transport = "fcc"\nbase_url = "http://[::1]:9090/"\n' if transport == "fcc" else ""
    config.write_text(f'[profiles.offline]\nbackend = "claude"\nkey_env = "{KEY_NAME}"\n'
                      f'{route}worker_timeout = 0.01\nmodel = "offline-model"\n', encoding="utf-8")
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
        if transport == "fcc":
            assert options.env["ANTHROPIC_BASE_URL"] == "http://[::1]:9090"
            assert options.env["ANTHROPIC_AUTH_TOKEN"] == KEY
        else:
            assert options.env["ANTHROPIC_BASE_URL"] == "https://api.anthropic.com"
            assert options.env["ANTHROPIC_API_KEY"] == KEY
        (Path(options.cwd) / "result.txt").write_text("ready", encoding="utf-8")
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
    monkeypatch.setattr(ChatClient, "models", lambda self: [])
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
    monkeypatch.setattr(ChatClient, "complete",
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


@pytest.mark.parametrize("corruption", [
    "unrecorded_origin", "legacy_ambiguous", "unrecorded_transport", "invalid_role", "invalid_model",
])
def test_resume_requires_explicit_profile_for_unrecoverable_claude(tmp_path, monkeypatch, capsys, corruption):
    (tmp_path / "plan.json").write_text(json.dumps(PLAN), encoding="utf-8")
    (tmp_path / "state.json").write_text(json.dumps({"repo": str(tmp_path)}), encoding="utf-8")
    selected = {"backend": "claude", "profile": "claude", "transport": "fcc",
                "base_url": "http://127.0.0.1:8082", "key_env": KEY_NAME, "model": "upstream/model"}
    runtime = {"selected": selected}
    if corruption == "unrecorded_origin":
        del selected["base_url"]
    elif corruption == "legacy_ambiguous":
        del selected["transport"]
    elif corruption == "unrecorded_transport":
        del selected["transport"]
        del selected["base_url"]
        selected["key_env"] = "ANTHROPIC_AUTH_TOKEN"
    elif corruption == "invalid_model":
        selected["model"] = {}
    else:
        runtime["routes"] = {"implementer": {**selected, "base_url": "https://example.invalid"}}
    (tmp_path / "runtime.json").write_text(json.dumps(runtime), encoding="utf-8")
    observed = []

    def orchestrator(*args, runtime, **kwargs):
        observed.append(runtime["selected"]["profile"])
        return SimpleNamespace(execute=lambda: {"status": "complete", "integration_branch": None,
                                               "integration_path": None, "tasks": {}})

    monkeypatch.setattr(cli, "Orchestrator", orchestrator)
    argv = ["resume", str(tmp_path)]
    assert cli.main(argv) == 1
    assert "Specify --profile explicitly" in capsys.readouterr().err
    assert observed == []
    assert cli.main(argv + ["--profile", "anthropic"]) == 0
    assert observed == ["anthropic"]


@pytest.mark.parametrize("base_url", [
    "http://localhost:8082?", "http://localhost:8082#", "http://localhost:8082//",
    "http://127.0.0.1:8082/v1", "http://user@localhost:8082", "http://127.1:8082",
    "http://2130706433:8082", "http://127.000.0.1:8082", "http://localhost.:8082",
    "http://localhost:0", "http://localhost:65536", "http://localhost:",
    "https://127.0.0.1.evil.invalid", "http://[::2]:8082", "http://[::1%25lo]:8082",
    "http://localhost\\@example.invalid", "http://local\thost", "ftp://127.0.0.1",
])
def test_cli_rejects_unsafe_fcc_origins(tmp_path, monkeypatch, capsys, base_url):
    request = tmp_path / "request.txt"
    request.write_text(PROMPT, encoding="utf-8")
    monkeypatch.setattr(cli, "git", lambda *args: "")
    assert cli.main(["plan", "--repo", str(tmp_path), "--request-file", str(request),
                     "--out", str(tmp_path / "plan.json"), "--profile", "claude",
                     "--base-url", base_url]) == 1
    assert "FCC base_url must be an HTTP(S) loopback origin" in capsys.readouterr().err


@pytest.mark.parametrize(("profile", "overrides", "origin", "auth_env"), [
    ("claude", ["--base-url", "https://localhost:8083/"], "https://127.0.0.1:8083", "ANTHROPIC_AUTH_TOKEN"),
    ("anthropic", [], "https://api.anthropic.com", "ANTHROPIC_API_KEY"),
])
def test_cli_uses_only_selected_provider_credential(tmp_path, monkeypatch, fake_sdk, profile, overrides,
                                                    origin, auth_env):
    request = tmp_path / "request.txt"
    request.write_text(PROMPT, encoding="utf-8")
    monkeypatch.setattr(cli, "git", lambda *args: "")
    credentials = {"ANTHROPIC_AUTH_TOKEN": "synthetic-token", "ANTHROPIC_API_KEY": "synthetic-api-key"}
    for name, value in credentials.items():
        monkeypatch.setenv(name, value)
    observed = []

    async def query(*, prompt, options):
        observed.append(options.env)
        yield ResultMessage(json.dumps(PLAN))

    fake_sdk.query = query
    assert cli.main(["plan", "--repo", str(tmp_path), "--request-file", str(request),
                     "--out", str(tmp_path / "plan.json"), "--profile", profile, *overrides]) == 0
    env, = observed
    assert env["ANTHROPIC_BASE_URL"] == origin
    assert {name: env[name] for name in credentials} == {
        name: value if name == auth_env else "" for name, value in credentials.items()
    }


def test_resume_model_override_cannot_silently_replace_a_saved_claude_route(tmp_path, monkeypatch, capsys):
    (tmp_path / "plan.json").write_text(json.dumps(PLAN), encoding="utf-8")
    (tmp_path / "state.json").write_text(json.dumps({"repo": str(tmp_path)}), encoding="utf-8")
    runtime = {
        "selected": {"backend": "claude", "profile": "claude", "transport": "fcc",
                     "base_url": "http://127.0.0.1:8082", "key_env": "ANTHROPIC_AUTH_TOKEN"},
        "routes": {"implementer": {"backend": "claude", "profile": "anthropic",
                                   "base_url": "https://api.anthropic.com"}},
    }
    (tmp_path / "runtime.json").write_text(json.dumps(runtime), encoding="utf-8")
    observed = []

    def orchestrator(*args, worker_routes, **kwargs):
        observed.append(worker_routes["implementer"]["base_url"])
        return SimpleNamespace(execute=lambda: {"status": "complete", "integration_branch": None,
                                               "integration_path": None, "tasks": {}})

    monkeypatch.setattr(cli, "Orchestrator", orchestrator)
    assert cli.main(["resume", str(tmp_path), "--model", "upstream/model"]) == 1
    assert "Specify --profile explicitly" in capsys.readouterr().err
    assert observed == []


def test_packaged_claude_profiles_use_distinct_transports():
    from vanguard import paths
    from vanguard.profiles import resolve_profile

    config = paths.default_config()
    _, fcc = resolve_profile(config, "claude")
    _, direct = resolve_profile(config, "anthropic")
    assert (fcc["transport"], fcc["key_env"]) == ("fcc", "ANTHROPIC_AUTH_TOKEN")
    assert (direct["transport"], direct["key_env"]) == ("direct", "ANTHROPIC_API_KEY")
