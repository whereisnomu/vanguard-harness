import json
import os
import tomllib
from pathlib import Path

import pytest

from vanguard.agents import CodexClient
from vanguard.launcher import codex_account_status, create_project, execute_request


def test_codex_planner_uses_cli_last_message_without_an_api_key(tmp_path, monkeypatch):
    import vanguard.agents as agents

    seen = {}
    def fake_run(argv, cwd, timeout, input_text=None):
        seen.update(argv=argv, cwd=cwd, timeout=timeout, prompt=input_text)
        output = Path(argv[argv.index("--output-last-message") + 1])
        output.write_text('{"name":"x"}', encoding="utf-8")
        return {"code": 0, "output": "", "seconds": 1.0}

    monkeypatch.setattr(agents, "run", fake_run)
    client = CodexClient("codex.exe", tmp_path, model="gpt-6.2-sol", timeout=40)
    message, usage = client.complete([{"role": "system", "content": "Return JSON"},
                                      {"role": "user", "content": "Create a tiny task plan"}])
    assert message == {"role": "assistant", "content": '{"name":"x"}'}
    assert usage == {}
    assert Path(seen["cwd"]) == tmp_path
    assert seen["argv"][0:2] == ["codex.exe", "exec"]
    assert seen["argv"][seen["argv"].index("--sandbox") + 1] == "read-only"
    assert "--ephemeral" in seen["argv"] and "--ignore-user-config" in seen["argv"]
    assert "OPENAI_API_KEY" not in seen["prompt"]
    assert "--model" in seen["argv"] and "gpt-6.2-sol" in seen["argv"]
    assert not any("mcp_servers." in arg for arg in seen["argv"])


def test_hermes_planner_selects_explicit_empty_toolset(tmp_path, monkeypatch):
    import vanguard.agents as agents
    import vanguard.cli as cli

    seen = {}

    def fake_run(argv, cwd, timeout, env=None, input_text=None):
        if argv[1:4] == ["config", "get", "model"]:
            return {"code": 0, "output": json.dumps({"provider": "openai-codex",
                    "default": "gpt-6.2-sol", "context_length": 500000}), "seconds": 0}
        seen.update(argv=argv, cwd=cwd, timeout=timeout, env=env, prompt=input_text)
        return {"code": 0, "output": '{"version": 1}', "seconds": 1.0}

    monkeypatch.setattr(agents, "run", fake_run)
    executable = tmp_path / "hermes.exe"
    planner = cli.planner_for({"backend": "hermes", "executable": str(executable),
                               "home": ".tools/hermes-home", "provider": "openai-codex",
                               "worker_timeout": 45}, {}, tmp_path, tmp_path)

    message, usage = planner.complete([{"role": "user", "content": "Return JSON"}])

    assert message == {"role": "assistant", "content": '{"version": 1}'}
    assert usage == {}
    assert seen["argv"][:4] == [str(executable), "chat", "--query-file", "-"]
    assert "--oneshot" in seen["argv"]
    assert "--safe-mode" not in seen["argv"]
    assert "--ignore-user-config" not in seen["argv"]
    assert "--ignore-rules" in seen["argv"]
    assert "--toolsets" in seen["argv"]
    assert seen["argv"][seen["argv"].index("--toolsets") + 1] == "bot_room"
    assert seen["argv"][seen["argv"].index("--provider") + 1] == "openai-codex"
    assert "--run-budget" not in seen["argv"]
    assert Path(seen["cwd"]) == tmp_path
    assert Path(seen["env"]["HERMES_HOME"]).name == "hermes-home"
    assert Path(seen["env"]["TERMINAL_CWD"]) == tmp_path


def test_hermes_preflight_rejects_stale_codex_route(tmp_path, monkeypatch):
    import vanguard.agents as agents

    def fake_run(*args, **kwargs):
        return {"code": 0, "output": json.dumps({"provider": "openai-codex",
                "default": "gpt-6.2-sol", "context_length": 16384,
                "base_url": "http://127.0.0.1:1234/v1"}), "seconds": 0}

    monkeypatch.setattr(agents, "run", fake_run)
    result = agents.hermes_config_preflight("hermes.exe", tmp_path / "home", tmp_path,
                                            "openai-codex", "gpt-6.2-sol")

    assert result["ready"] is False
    assert "model.base_url must be unset for openai-codex" in result["issues"]
    assert "model.context_length must be at least 64000" in result["issues"]


def test_hermes_planner_fails_before_chat_when_preflight_is_bad(tmp_path, monkeypatch):
    import vanguard.agents as agents

    calls = []

    def fake_run(argv, *args, **kwargs):
        calls.append(argv)
        return {"code": 0, "output": json.dumps({"provider": "openai-codex",
                "default": "gpt-6.2-sol", "context_length": 16384,
                "base_url": "http://127.0.0.1:1234/v1"}), "seconds": 0}

    monkeypatch.setattr(agents, "run", fake_run)
    planner = agents.HermesClient("hermes.exe", tmp_path / "home", tmp_path,
                                  model="gpt-6.2-sol", provider="openai-codex")

    with pytest.raises(RuntimeError, match="Hermes preflight failed"):
        planner.complete([{"role": "user", "content": "Return JSON"}])

    assert len(calls) == 1
    assert calls[0][1:4] == ["config", "get", "model"]


def test_doctor_reports_hermes_provider_without_probing_auth(tmp_path, monkeypatch):
    import vanguard.cli as cli

    executable = tmp_path / "hermes.exe"
    executable.touch()
    calls = []

    class FakeClient:
        def models(self):
            return []

    def fake_run(argv, cwd, timeout, env=None, input_text=None):
        calls.append((argv, env))
        if argv[1:4] == ["config", "get", "model"]:
            return {"code": 0, "output": json.dumps({"provider": "openai-codex",
                    "default": "gpt-6.2-sol", "context_length": 500000}), "seconds": 0}
        return {"code": 0, "output": "Hermes Agent v-test", "seconds": 0}

    monkeypatch.setattr(cli, "client_for", lambda *args: FakeClient())
    monkeypatch.setattr(cli, "run", fake_run)
    monkeypatch.setattr(cli, "hermes_config_preflight", lambda *args: {"ready": True})
    cfg = {"default_profile": "lmstudio", "profiles": {
        "lmstudio": {"backend": "local"},
        "hermes": {"backend": "hermes", "executable": "hermes.exe", "home": ".hermes",
                   "provider": "openai-codex"},
    }, "memory": {"honcho_key_env": "MISSING_KEY"}}

    result = cli.doctor(cfg, tmp_path)

    assert result["hermes"]["provider"] == "openai-codex"
    assert result["hermes"]["cli"]["reachable"] is True
    assert result["hermes"]["preflight"]["ready"] is True
    assert result["hermes"]["auth"].startswith("not probed")
    assert calls[0][0][-1] == "--version"


def test_codex_worker_registers_browser_only_for_opted_in_task(tmp_path, monkeypatch):
    import vanguard.agents as agents

    install = tmp_path / "Vanguard's installation"
    skills = install / ".agents" / "skills"
    skill = skills / "vanguard-fast-browser"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("Use browser_batch", encoding="utf-8")
    server = install / "integrations" / "fast-browser" / "server.cjs"
    dependency = server.parent / "node_modules" / "playwright-core" / "package.json"
    dependency.parent.mkdir(parents=True)
    dependency.touch()
    server.touch()
    node = str(install / 'Node "quoted" path' / "node")
    monkeypatch.setattr("shutil.which", lambda _: node)
    codex_home = tmp_path / "Codex home"
    codex_home.mkdir()
    config = codex_home / "config.toml"
    config.write_text('model = "existing"\n', encoding="utf-8")
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    calls = []

    def fake_run(argv, cwd, timeout, env=None, input_text=None):
        calls.append((argv, env))
        return {"code": 0, "output": "", "seconds": 0}

    monkeypatch.setattr(agents, "run", fake_run)
    run_dir = tmp_path / "run"
    (run_dir / "evidence").mkdir(parents=True)
    project = tmp_path / "target project"
    project.mkdir()
    context = {"run_dir": run_dir, "spec": "Local QA", "skills_root": str(skills)}
    task = {"id": "qa", "prompt": "Inspect localhost UI", "paths": [], "checks": []}
    worker = agents.CodexWorker("codex.exe", windows_sandbox="mxc")
    worker(task, project, context)
    worker(dict(task, skills=["vanguard-fast-browser"]), project, context)

    ordinary, ordinary_env = calls[0]
    opted_in, opted_in_env = calls[1]
    expected = ["codex.exe", "exec", "--ignore-user-config", "--ephemeral",
                "--sandbox", "workspace-write", "-c", 'approval_policy="never"', "--json"]
    if os.name == "nt":
        expected += ["-c", 'windows.sandbox="mxc"']
    assert ordinary == expected + ["-"]
    assert opted_in[:len(expected)] == expected
    assert opted_in[-1] == "-"
    overrides = opted_in[len(expected):-1]
    assert overrides[::2] == ["-c", "-c", "-c"]
    assert tomllib.loads("\n".join(overrides[1::2])) == {
        "mcp_servers": {"vanguard_fast_browser": {
            "command": node,
            "args": [str(server)],
            "tools": {"browser_batch": {"approval_mode": "approve"}},
        }}
    }
    assert ordinary_env is opted_in_env is None
    assert config.read_text(encoding="utf-8") == 'model = "existing"\n'
    assert list(codex_home.iterdir()) == [config]

    dependency.unlink()
    with pytest.raises(ValueError, match="python tools/fast-browser-setup.py setup"):
        worker(dict(task, skills=["vanguard-fast-browser"]), project, context)
    assert len(calls) == 2


@pytest.mark.skipif(os.name != "nt", reason="Windows sandbox option is platform-specific")
def test_codex_planner_applies_configured_windows_sandbox(tmp_path, monkeypatch):
    import vanguard.agents as agents

    seen = {}
    def fake_run(argv, cwd, timeout, input_text=None):
        seen["argv"] = argv
        output = Path(argv[argv.index("--output-last-message") + 1])
        output.write_text('{"name":"x"}', encoding="utf-8")
        return {"code": 0, "output": "", "seconds": 1.0}

    monkeypatch.setattr(agents, "run", fake_run)
    client = CodexClient("codex.exe", tmp_path, windows_sandbox="mxc")
    client.complete([{"role": "user", "content": "Return JSON"}])
    index = seen["argv"].index('windows.sandbox="mxc"')
    assert seen["argv"][index - 1] == "-c"


@pytest.mark.skipif(os.name != "nt", reason="Windows sandbox option is platform-specific")
def test_codex_worker_applies_configured_windows_sandbox(tmp_path, monkeypatch):
    import vanguard.agents as agents

    seen = {}
    def fake_run(argv, cwd, timeout, env=None, input_text=None):
        seen["argv"] = argv
        seen["prompt"] = input_text
        return {"code": 0, "output": "done", "seconds": 1.0}

    monkeypatch.setattr(agents, "run", fake_run)
    run_dir = tmp_path / "run"
    (run_dir / "evidence").mkdir(parents=True)
    worker = agents.CodexWorker("codex.exe", windows_sandbox="mxc")
    worker({"id": "slice", "role": "implementer", "prompt": "Do one thing", "paths": [], "checks": []},
           tmp_path, {"run_dir": run_dir, "attempt": 1, "spec": "A small spec"})
    index = seen["argv"].index('windows.sandbox="mxc"')
    assert seen["argv"][index - 1] == "-c"
    assert "git diff --check" in seen["prompt"]


def test_codex_profile_passes_windows_sandbox_to_planner_and_worker(tmp_path, monkeypatch):
    import vanguard.cli as cli

    monkeypatch.setattr(cli.shutil, "which", lambda _: "codex.exe")
    selected = {"backend": "codex", "executable": "codex.exe", "windows_sandbox": "mxc"}
    planner = cli.planner_for(selected, {}, tmp_path, tmp_path)
    worker = cli.worker_for(selected, {}, tmp_path)
    assert planner.windows_sandbox == "mxc"
    assert worker.windows_sandbox == "mxc"


def test_codex_profile_rejects_non_chatgpt_auth_for_plus_mode(tmp_path, monkeypatch):
    import vanguard.launcher as launcher

    monkeypatch.setattr(launcher, "codex_executable", lambda cfg, root: "codex.exe")
    monkeypatch.setattr(launcher, "run", lambda *a, **k: {"code": 0, "output": "Logged in using API key"})
    with pytest.raises(ValueError, match="ChatGPT"):
        codex_account_status({"profiles": {"codex": {}}}, tmp_path, require_chatgpt=True)


def test_execute_request_runs_reviewed_plan_with_selected_codex_profile(tmp_path, monkeypatch):
    import vanguard.cli as cli

    repo = create_project(tmp_path / "project")
    class Planner:
        def complete(self, messages, tools=None):
            return {"role": "assistant", "content": json.dumps({"version": 1, "name": "Greeting",
                "spec": "Create greeting.txt containing hello", "tasks": [{"id": "greeting",
                "title": "Greeting", "prompt": "Write hello", "paths": ["greeting.txt"],
                "classification": {"intent": "implement", "domain": "software", "rationale": "Write hello",
                                   "confidence": 1, "tools": [], "unavailable": []},
                "checks": [["{python}", "-c", "print('check')"]]}],
                "integration_checks": [["{python}", "-c", "print('check')"]]})}, {}

    calls = []
    def fake_cli(argv):
        calls.extend(argv)
        run_dir = Path(argv[argv.index("--run-dir") + 1])
        run_dir.mkdir(parents=True)
        (run_dir / "state.json").write_text(json.dumps({"status": "complete", "integration_path": "result"}),
                                            encoding="utf-8")
        return 0

    monkeypatch.setattr(cli, "main", fake_cli)
    result = execute_request(repo, "Create a greeting", tmp_path / "jobs", Planner(), model=None,
                             approve=lambda plan, path: True, worker_profile="codex")
    assert result["status"] == "complete"
    assert calls[calls.index("--profile") + 1] == "codex"
    assert "--model" not in calls


def test_menu_lists_codex_runs_for_resume(tmp_path):
    from vanguard.launcher import resumable_runs

    root = tmp_path / "harness"
    repo = create_project(tmp_path / "user-project")
    run = root / ".vanguard" / "runs" / "codex-run"
    run.mkdir(parents=True)
    (run / "runtime.json").write_text(json.dumps({"selected": {"backend": "codex"}}), encoding="utf-8")
    (run / "state.json").write_text(json.dumps({"status": "paused", "repo": str(repo)}), encoding="utf-8")
    assert [item[0].parent.name for item in resumable_runs(root)] == ["codex-run"]


def test_menu_defaults_to_hermes_for_new_tasks(tmp_path, monkeypatch):
    import builtins
    import vanguard.cli as cli
    import vanguard.launcher as launcher

    root = tmp_path / "harness"
    root.mkdir()
    repo = create_project(tmp_path / "user-project")
    cfg = {"default_profile": "hermes",
           "profiles": {"hermes": {"backend": "hermes", "model": "gpt-6.2-sol"},
                        "codex": {"backend": "codex", "model": "gpt-6.2-sol"},
                        "lmstudio": {"backend": "local"}}}
    inputs = iter(["1", str(repo), "Add a small feature", ".", "", "0"])
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(inputs))
    monkeypatch.setattr(launcher, "codex_account_status", lambda *a, **kw: "chatgpt")
    monkeypatch.setattr(cli, "planner_for", lambda selected, *a: ("planner", selected["backend"]))
    seen = {}
    def fake_execute(*args, **kwargs):
        seen.update(planner=args[3], model=args[4], worker_profile=kwargs["worker_profile"])
        return {"status": "planned", "plan_path": root / "plan.json"}
    monkeypatch.setattr(launcher, "execute_request", fake_execute)

    assert launcher.menu(cfg, root) == 0
    assert seen == {"planner": ("planner", "hermes"), "model": "gpt-6.2-sol", "worker_profile": "hermes"}
