import json

import pytest

from vanguard.launcher import create_project, ensure_model, execute_request, local_resumable_runs
from vanguard.process import git


def test_new_project_is_ready_for_work_and_existing_files_are_not_committed(tmp_path):
    path = create_project(tmp_path / "new-project")
    assert git(path, "status", "--porcelain") == ""
    assert (path / "README.md").exists()
    occupied = tmp_path / "existing"
    occupied.mkdir()
    (occupied / "user.txt").write_text("User work")
    with pytest.raises(ValueError, match="empty"):
        create_project(occupied)
    assert not (occupied / ".git").exists()


def test_text_request_creates_reviewable_plan_before_any_worker_starts(tmp_path):
    repo = create_project(tmp_path / "project")
    class Planner:
        def complete(self, messages, tools=None):
            return {"role": "assistant", "content": json.dumps({"version": 1, "name": "Greeting",
                "spec": "Create greeting.txt containing hello", "tasks": [{"id": "greeting",
                "title": "Greeting", "prompt": "Write hello", "paths": ["greeting.txt"],
                "checks": [["{python}", "-c", "print('check')"]]}],
                "integration_checks": [["{python}", "-c", "print('check')"]]})}, {}
    result = execute_request(repo, "Create a greeting", tmp_path / "jobs", Planner(),
                             model="synthetic", approve=lambda plan, path: False)
    assert result["status"] == "planned"
    assert result["plan_path"].is_file()
    assert result["request_path"].read_text() == "Create a greeting"
    assert not (repo / "greeting.txt").exists()
    assert git(repo, "status", "--porcelain") == ""


def test_resume_prefers_the_saved_model_if_its_instance_has_unloaded(tmp_path, monkeypatch):
    import builtins
    import vanguard.launcher as launcher

    root = tmp_path / "harness"
    root.mkdir()
    ui = root / ".vanguard" / "ui.json"
    ui.parent.mkdir()
    ui.write_text(json.dumps({"model": "old-qwen-alias", "model_key": "qwen/qwen3.5-9b"}), encoding="utf-8")

    class Client:
        def __init__(self, *args, **kwargs): pass
        def request(self, path):
            assert path == "/api/v1/models"
            return {"models": [
                {"key": "qwen3.8-9b-abliterated-25", "type": "llm", "capabilities": {"trained_for_tool_use": True}},
                {"key": "qwen/qwen3.5-9b", "type": "llm", "capabilities": {"trained_for_tool_use": True}},
            ]}

    calls = []
    monkeypatch.setattr(launcher, "ChatClient", Client)
    monkeypatch.setattr(launcher, "run", lambda argv, *a, **kw: calls.append(argv) or {"code": 0, "output": ""})
    monkeypatch.setattr(builtins, "input", lambda prompt: "")
    selected = ensure_model({"profiles": {"lmstudio": {"base_url": "http://127.0.0.1:1234/v1"}}}, root,
                            preferred="old-qwen-alias")
    assert calls[0][2] == "qwen/qwen3.5-9b"
    assert selected == "vanguard-local"


def test_menu_resume_hides_disposable_fixture_projects(tmp_path):
    root = tmp_path / "harness"
    fixture_repo = root / ".vanguard" / "demo" / "sample" / "project"
    user_repo = tmp_path / "my-project"
    for run_id, repo in (("demo-fixture", fixture_repo), ("user-run", user_repo)):
        run = root / ".vanguard" / "runs" / run_id
        run.mkdir(parents=True)
        (run / "runtime.json").write_text(json.dumps({"selected": {"backend": "local"}}), encoding="utf-8")
        (run / "state.json").write_text(json.dumps({"status": "paused", "repo": str(repo)}), encoding="utf-8")
    assert [row[0].parent.name for row in local_resumable_runs(root)] == ["user-run"]
