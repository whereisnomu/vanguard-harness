import json

import pytest

from vanguard.goals import GoalStore
from vanguard import requirements_intake


def test_new_requests_get_distinct_durable_goals_and_resume_reuses_one(tmp_path):
    repo = tmp_path / "project"
    jobs = tmp_path / ".vanguard" / "jobs"
    job, state, decision = requirements_intake.start(jobs, "mcp", "Исправь ошибку", repo, {})
    assert job is not None
    store = GoalStore(jobs.parent / "goals")
    goal = store.get(decision["goal_id"], repo)
    assert goal["objective"] == "Исправь ошибку"
    assert goal["status"] == "active"
    assert goal["next_action"] == "formalize"
    _, resumed, decision2 = requirements_intake.receive(
        jobs, "mcp", "Исправь ошибку", repo, {}, intake_id=job.name,
        answers={"reproduction": "При запуске ошибка, ожидается успешный запуск"},
    )
    assert resumed["goal_id"] == decision2["goal_id"] == goal["id"]
    _, _, other = requirements_intake.start(jobs, "mcp", "Исправь ошибку", repo, {})
    assert other["goal_id"] != goal["id"]
    with pytest.raises(ValueError, match="project"):
        store.get(goal["id"], tmp_path / "another")


def test_plan_and_run_updates_preserve_goal_identity(tmp_path):
    repo = tmp_path / "project"
    store = GoalStore(tmp_path / "goals")
    goal = store.create(repo, "Добавить экспорт")
    plan = {"goal": {"objective": "planner name", "success_criteria": ["CSV tests pass"],
                     "status": "active", "next_action": "export", "source": "planner"}}
    bound = store.bind_plan(goal["id"], repo, plan)
    assert bound["goal"]["id"] == goal["id"]
    assert bound["goal"]["objective"] == "Добавить экспорт"
    assert bound["goal"]["success_criteria"] == ["CSV tests pass"]
    store.record_run(repo, {**bound["goal"], "status": "paused", "next_action": "resume-run"}, "run-1")
    saved = store.get(goal["id"], repo)
    assert saved["status"] == "paused"
    assert saved["run_id"] == "run-1"
    assert saved["history"][-1]["event"] == "run_update"
    assert json.loads((tmp_path / "goals" / (goal["id"] + ".json")).read_text(encoding="utf-8"))["id"] == goal["id"]


def test_client_report_is_distinguished_from_controller_verification(tmp_path):
    store = GoalStore(tmp_path / "goals")
    repo = tmp_path / "project"
    goal = store.create(repo, "Ответить на вопрос")
    result = store.report(goal["id"], repo, "completed", ["Ответ дан"], "Ответ отправлен в чат")
    assert result["verification"] == "client-reported"
    assert result["status"] == "completed"
    with pytest.raises(ValueError):
        store.report(goal["id"], repo, "completed", ["Ответ дан"], "Повтор")


def test_research_workspace_retains_goal_id(tmp_path):
    from vanguard.launcher import create_project
    from vanguard.research import init_workspace, status

    repo = create_project(tmp_path / "project")
    goal = GoalStore(tmp_path / "goals").create(repo, "Investigate cache performance")
    result = init_workspace(repo, "cache", "Investigate cache performance", requirements_spec="",
                            goal_id=goal["id"])
    assert status(result["workspace"])["goal_id"] == goal["id"]


def test_long_requests_keep_full_identity_when_plan_objective_is_bounded(tmp_path):
    repo = tmp_path / "project"
    store = GoalStore(tmp_path / "goals")
    request = "Implement " + "x" * 4100 + " with validation"
    goal = store.for_event(repo, request, "client", "session", "turn")
    assert len(goal["objective"]) == 4000
    assert goal["request"] == request
    assert store.for_event(repo, request, "client", "session", "turn")["id"] == goal["id"]
    with pytest.raises(ValueError, match="different request"):
        store.for_event(repo, request + " changed", "client", "session", "turn")


def test_generic_cli_handoff_passes_goal_and_waits_for_evidence(tmp_path, monkeypatch, capsys):
    import sys

    from vanguard import cli

    repo = tmp_path / "project"
    repo.mkdir()
    request = tmp_path / "request.txt"
    request.write_text("Add export", encoding="utf-8")
    output = tmp_path / "child.json"
    script = ("import os,sys,json; from pathlib import Path; "
              "Path(sys.argv[1]).write_text(json.dumps({'id':os.environ['VANGUARD_GOAL_ID'],"
              "'file':os.environ['VANGUARD_GOAL_FILE'],'input':sys.stdin.read()}))")
    monkeypatch.setattr(cli, "config", lambda _: ({}, tmp_path / "harness"))
    assert cli.main(["goal", "exec", "--repo", str(repo), "--request-file", str(request),
                     "--stdin-prompt", "--", sys.executable, "-c", script, str(output)]) == 0
    child = json.loads(output.read_text(encoding="utf-8"))
    assert child["input"].startswith("Add export\n\nVanguard goal_id " + child["id"])
    saved = GoalStore(tmp_path / "harness" / ".vanguard/goals").get(child["id"], repo)
    assert saved["status"] == "paused"
    assert saved["next_action"] == "review-client-result"
    assert child["id"] in capsys.readouterr().err

def test_readonly_audit_retains_goal_without_modifying_project(tmp_path):
    from vanguard.launcher import create_project, prepare_request
    from vanguard.process import git

    repo = create_project(tmp_path / "project")
    result = prepare_request(repo, "Inspect dependencies", tmp_path / "jobs", planner=None, mode="audit")
    assert result["execution_allowed"] is False
    assert GoalStore(tmp_path / "goals").get(result["goal_id"], repo)["objective"] == "Inspect dependencies"
    assert not git(repo, "status", "--porcelain")
