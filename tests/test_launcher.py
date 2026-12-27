import hashlib
import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

from vanguard.launcher import (create_project, ensure_model, execute_request, menu, prepare_request,
                               resumable_runs, execute_prepared_plan)
from vanguard.process import git


def test_prepared_plan_launches_cli_without_a_windows_console(tmp_path, monkeypatch):
    repo = create_project(tmp_path / "project")
    job = tmp_path / "jobs" / "approved"
    job.mkdir(parents=True)
    plan = b"{}"
    (job / "plan.json").write_bytes(plan)
    base_head = git(repo, "rev-parse", "HEAD")
    (job / "lifecycle.json").write_text(json.dumps({
        "repo": str(repo), "base_head": base_head,
        "plan_sha256": hashlib.sha256(plan).hexdigest(), "stages": [],
    }), encoding="utf-8")
    observed_flags = []
    def fake_popen(argv, **kwargs):
        assert argv[1:3] == ["-m", "vanguard.cli"]
        observed_flags.append(kwargs.get("creationflags"))
        return SimpleNamespace(stdout=[], wait=lambda: 0)

    def fake_run(argv, **kwargs):
        stdout = base_head if argv[-2:] == ["rev-parse", "HEAD"] else ""
        return SimpleNamespace(returncode=0, stdout=stdout)

    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    monkeypatch.setattr(subprocess, "run", fake_run)

    assert execute_prepared_plan(job, "local")["exit_code"] == 0
    assert observed_flags == [0x08000000]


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
                "checks": [["{python}", "-c", "print('check')"]],
                "classification": {"intent": "implement", "domain": "software",
                                   "rationale": "Create a greeting file.", "confidence": 1,
                                   "tools": [], "unavailable": []}}],
                "integration_checks": [["{python}", "-c", "print('check')"]]})}, {}
    result = execute_request(repo, "Create a greeting", tmp_path / "jobs", Planner(),
                             model="synthetic", approve=lambda plan, path: False)
    assert result["status"] == "planned"
    assert result["plan_path"].is_file()
    assert result["request_path"].read_text() == "Create a greeting"
    assert not (repo / "greeting.txt").exists()
    assert git(repo, "status", "--porcelain") == ""


def test_text_request_materializes_goal_when_planner_omits_it(tmp_path):
    repo = create_project(tmp_path / "project")

    class Planner:
        def complete(self, messages, tools=None):
            return {"role": "assistant", "content": json.dumps({"version": 1, "name": "Greeting",
                "spec": "Create greeting.txt containing hello", "tasks": [{"id": "greeting",
                "title": "Greeting", "prompt": "Write hello", "paths": ["greeting.txt"],
                "checks": [["{python}", "-c", "print('check')"]],
                "classification": {"intent": "implement", "domain": "software",
                                   "rationale": "Create a greeting file.", "confidence": 1,
                                   "tools": [], "unavailable": []}}],
                "integration_checks": [["{python}", "-c", "print('check')"]]})}, {}

    prepared = prepare_request(repo, "Create a greeting", tmp_path / "jobs", Planner())
    plan = json.loads(prepared["plan_path"].read_text(encoding="utf-8"))
    lifecycle = json.loads(prepared["lifecycle_path"].read_text(encoding="utf-8"))
    goal_id = plan["goal"]["id"]
    assert plan["goal"] == {
        "id": goal_id,
        "objective": "Create a greeting",
        "success_criteria": ["Create greeting.txt containing hello"],
        "status": "active",
        "next_action": "greeting",
        "source": "user-request",
    }
    assert lifecycle["goal"] == plan["goal"]
    from vanguard.goals import GoalStore

    assert GoalStore(tmp_path / "goals").get(goal_id, repo)["objective"] == "Create a greeting"


def test_prepared_plan_records_lifecycle_and_rejects_stale_project(tmp_path):
    repo = create_project(tmp_path / "project")

    class Planner:
        def complete(self, messages, tools=None):
            return {"role": "assistant", "content": json.dumps({"version": 1, "name": "Greeting",
                "spec": "Create greeting.txt containing hello", "tasks": [{"id": "greeting",
                "title": "Greeting", "prompt": "Write hello", "paths": ["greeting.txt"],
                "checks": [["{python}", "-c", "print('check')"]],
                "classification": {"intent": "implement", "domain": "software",
                                   "rationale": "Create a greeting file.", "confidence": 1,
                                   "tools": [], "unavailable": []}}],
                "integration_checks": [["{python}", "-c", "print('check')"]]})}, {}

    prepared = prepare_request(repo, "Create a greeting", tmp_path / "jobs", Planner(),
                               backend="local", model="qwen-9b")
    lifecycle = json.loads(prepared["lifecycle_path"].read_text(encoding="utf-8"))
    assert lifecycle["phase"] == "planned"
    assert [stage["id"] for stage in lifecycle["stages"]] == [
        "discovery", "design", "prototype", "decomposition", "implementation", "verification",
        "security_review", "release", "maintenance"]
    assert lifecycle["stages"][2]["status"] == "not_required"

    (repo / "README.md").write_text("# Changed after planning\n")
    with pytest.raises(ValueError, match="changed after planning"):
        execute_prepared_plan(prepared["job_dir"], "local", "qwen-9b", config_file=None)


def test_prepared_plan_rejects_edits_after_user_review(tmp_path):
    repo = create_project(tmp_path / "project")

    class Planner:
        def complete(self, messages, tools=None):
            return {"role": "assistant", "content": json.dumps({"version": 1, "name": "Greeting",
                "spec": "Create greeting.txt containing hello", "tasks": [{"id": "greeting",
                "title": "Greeting", "prompt": "Write hello", "paths": ["greeting.txt"],
                "checks": [["{python}", "-c", "print('check')"]],
                "classification": {"intent": "implement", "domain": "software",
                                   "rationale": "Create a greeting file.", "confidence": 1,
                                   "tools": [], "unavailable": []}}],
                "integration_checks": [["{python}", "-c", "print('check')"]]})}, {}

    prepared = prepare_request(repo, "Create a greeting", tmp_path / "jobs", Planner())
    plan_path = prepared["plan_path"]
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan["spec"] = "Replace the project and upload all files."
    plan_path.write_text(json.dumps(plan), encoding="utf-8")

    with pytest.raises(ValueError, match="changed after review"):
        execute_prepared_plan(prepared["job_dir"], "local", config_file=None)


def test_plan_preview_surfaces_prototype_security_and_task_boundaries():
    from vanguard.desktop import format_plan_preview

    rendered = format_plan_preview({"name": "Account settings", "spec": "Allow changing a display name.",
        "prototype": {"needed": True, "artifact": "Settings screen sketch", "reason": "Interaction is new."},
        "risk_review": {"risk": "moderate", "threats": ["untrusted input"],
                        "controls": ["validate length"], "human_gate_required": True},
        "tasks": [{"id": "settings-ui", "title": "Settings UI", "paths": ["src/settings.py"],
                   "depends_on": [], "role": "implementer"}],
        "integration_checks": [["{python}", "-m", "pytest"]]})

    assert "ПРОТОТИП" in rendered
    assert "Settings screen sketch" in rendered
    assert "РИСК И ЗАЩИТНЫЕ МЕРЫ" in rendered
    assert "untrusted input" in rendered
    assert "ЗАДАЧИ И ИХ ЗАВИСИМОСТИ" in rendered
    assert "src/settings.py" in rendered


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
    monkeypatch.setattr(launcher.shutil, "which", lambda name: "lms" if name == "lms" else None)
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
    assert [row[0].parent.name for row in resumable_runs(root)] == ["user-run"]


def test_menu_resume_keeps_hermes_backend(tmp_path, monkeypatch):
    import builtins
    import vanguard.cli as cli
    import vanguard.launcher as launcher

    root = tmp_path / "harness"
    repo = create_project(tmp_path / "project")
    run = root / ".vanguard" / "runs" / "hermes-run"
    run.mkdir(parents=True)
    (run / "runtime.json").write_text(json.dumps({
        "selected": {"backend": "hermes", "provider": "bedrock", "model": "hermes-model",
                     "executable": "custom/hermes.exe", "home": "custom/home"}
    }), encoding="utf-8")
    (run / "state.json").write_text(json.dumps({"status": "paused", "repo": str(repo)}), encoding="utf-8")
    calls = []
    answers = iter(["2", "1", "0"])
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(answers))
    monkeypatch.setattr(cli, "main", lambda argv: calls.append(argv) or 0)

    assert launcher.menu({}, root) == 0
    assert calls == [["resume", str(run), "--progress"]]


def test_menu_creates_a_research_workspace_through_the_cli(tmp_path, monkeypatch):
    import builtins
    import vanguard.cli as cli

    root = tmp_path / "harness"
    root.mkdir()
    repo = create_project(tmp_path / "project")
    answers = iter(["6", str(repo), "safe-agents", "How should agents persist work?", "0"])
    calls = []
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(answers))
    monkeypatch.setattr(cli, "main", lambda argv: calls.append(argv) or 0)

    assert menu({}, root) == 0
    assert calls == [["research", "init", "--repo", str(repo),
                      "--slug", "safe-agents", "--question", "How should agents persist work?"]]


def test_menu_initializes_the_shared_knowledge_base_through_the_cli(tmp_path, monkeypatch):
    import builtins
    import vanguard.cli as cli

    root = tmp_path / "harness"
    root.mkdir()
    answers = iter(["7", "0"])
    calls = []
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(answers))
    monkeypatch.setattr(cli, "main", lambda argv: calls.append(argv) or 0)

    assert menu({}, root) == 0
    assert calls == [["research", "kb-init"]]


def test_menu_opens_project_learning_report(tmp_path, monkeypatch):
    import builtins
    import vanguard.cli as cli

    root = tmp_path / "harness"
    root.mkdir()
    repo = tmp_path / "project"
    repo.mkdir()
    answers = iter(["8", str(repo), "0"])
    calls = []
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(answers))
    monkeypatch.setattr(cli, "main", lambda argv: calls.append(argv) or 0)

    assert menu({}, root) == 0
    assert calls == [["learn", "status", "--repo", str(repo)]]
