import json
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


def test_menu_defaults_to_codex_plus_for_new_tasks(tmp_path, monkeypatch, capsys):
    import builtins
    import vanguard.cli as cli
    import vanguard.launcher as launcher

    root = tmp_path / "harness"
    root.mkdir()
    repo = create_project(tmp_path / "user-project")
    cfg = {"profiles": {"codex": {"backend": "codex", "model": "gpt-6.2-sol"},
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
    assert seen == {"planner": ("planner", "codex"), "model": "gpt-6.2-sol", "worker_profile": "codex"}
    assert "Codex" in capsys.readouterr().out
