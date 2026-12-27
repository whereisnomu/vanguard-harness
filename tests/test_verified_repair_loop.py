"""Controller acceptance drives bounded repair in a real disposable Git worktree."""

import json

import pytest

from vanguard.agents import messages_for
from vanguard.process import git
from vanguard.runner import Orchestrator
from vanguard.sessions import WorkPaused


@pytest.fixture
def project(tmp_path):
    repo = tmp_path / "project"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    (repo / "README.md").write_text("Fixture\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@localhost", "commit", "-m", "initial")
    plan = {
        "version": 1, "name": "Repair", "spec": "Produce the value 3.",
        "tasks": [{"id": "value", "title": "Write value", "prompt": "Write 3 to value.txt",
                   "paths": ["value.txt"], "depends_on": [],
                   "checks": [["{python}", "-c", "from pathlib import Path; assert Path('value.txt').read_text() == '3'"]]}],
        "integration_checks": [["{python}", "-c", "print('ok')"]],
    }
    return repo, plan, tmp_path / "run"


def test_controller_repairs_twice_using_latest_failure(project):
    repo, plan, run = project
    feedback = []

    def worker(task, directory, context):
        feedback.append(context.get("verification_feedback"))
        (directory / "value.txt").write_text(str(len(feedback)), encoding="utf-8")
        return {"summary": "fixture"}

    result = Orchestrator(repo, plan, run, worker=worker,
                          worker_routes={"implementer": {"backend": "opencode", "verified_repair_attempts": 2}}).execute()
    assert result["status"] == "complete"
    assert len(feedback) == 3 and feedback[0] is None
    assert all(item["failed_check_count"] == 1 for item in feedback[1:])
    evidence = json.loads((run / "evidence" / "value-1.json").read_text(encoding="utf-8"))
    assert [item["attempt"] for item in evidence["repairs"]] == [1, 2]
    assert (repo / "value.txt").exists() is False


def test_controller_stops_at_repair_limit(project):
    repo, plan, run = project
    calls = []

    def worker(task, directory, context):
        calls.append(1)
        (directory / "value.txt").write_text("wrong", encoding="utf-8")
        return {"summary": "fixture"}

    result = Orchestrator(repo, plan, run, worker=worker,
                          worker_routes={"implementer": {"backend": "codex", "verified_repair_attempts": 2}}).execute()
    assert result["status"] == "failed"
    assert len(calls) == 3


@pytest.mark.parametrize("pause_phase", ["worker", "checks"])
def test_resume_preserves_repair_feedback_and_does_not_repeat_completed_worker(project, pause_phase):
    repo, plan, run = project
    calls = []
    paused = False
    routes = {"implementer": {"backend": "codex", "verified_repair_attempts": 2}}

    def worker(task, directory, context):
        nonlocal paused
        index = context.get("repair_index", 0)
        if pause_phase == "worker" and index == 1 and not paused:
            paused = True
            raise WorkPaused("Pause before repair")
        calls.append(index)
        if index:
            assert context["verification_feedback"]["failed_check_count"] == 1
        (directory / "value.txt").write_text("3" if index else "wrong", encoding="utf-8")
        return {"summary": "fixture"}

    class PausingOrchestrator(Orchestrator):
        def observe_check(self, key, phase, index, argv, directory, **kwargs):
            nonlocal paused
            if pause_phase == "checks" and phase == "acceptance" and not paused:
                paused = True
                raise WorkPaused("Pause before checks")
            return super().observe_check(key, phase, index, argv, directory, **kwargs)

    first = PausingOrchestrator(repo, plan, run, worker=worker, worker_routes=routes).execute()
    assert first["status"] == "paused"
    result = Orchestrator(repo, plan, run, worker=worker, worker_routes=routes, resume=True).execute()
    assert result["status"] == "complete"
    assert calls == [0, 1]


@pytest.mark.parametrize("backend", ["hermes", "opencode", "claude"])
def test_external_prompt_includes_latest_controller_feedback(tmp_path, backend):
    feedback = {"failed_check_count": 1, "failures": [{"output": "expected value 3"}]}
    messages = messages_for({"id": "value", "checks": []}, tmp_path,
                            {"spec": "Write the value.", "verification_feedback": feedback,
                             "repair_index": 2}, backend=backend)
    payload = json.loads(messages[1]["content"].split("\n\nFull controller specification:")[0])
    assert payload["verification_feedback"] == feedback
    assert payload["repair_index"] == 2
