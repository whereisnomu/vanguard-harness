"""Controller outcome records are bound to checked candidate revisions."""

import json

from vanguard.outcomes import OutcomeStore
from vanguard.process import git
from vanguard.runner import Orchestrator


def _repo(path):
    path.mkdir()
    git(path, "init", "-b", "main")
    (path / "README.md").write_text("Fixture project\n", encoding="utf-8")
    git(path, "add", ".")
    git(path, "-c", "user.name=Test", "-c", "user.email=test@localhost", "commit", "-m", "initial")
    return path


def _plan(check):
    return {
        "version": 1,
        "plan_contract": "outcomes-v1",
        "name": "Strict outcome verification",
        "spec": "A required outcome follows its controller check.",
        "tasks": [{
            "id": "verify",
            "title": "Verify generated file",
            "prompt": "Create result.txt",
            "depends_on": [],
            "paths": ["result.txt"],
            "checks": [check],
            "requires": ["files", "terminal"],
            "outcomes": [{"id": "result-created", "criterion": "result.txt contains accepted", "required": True}],
            "verification": [{"outcome_id": "result-created", "check_index": 0}],
            "execution_budget": {"worker_seconds": 900, "max_new_attempts": 2},
        }],
        "integration_checks": [["{python}", "-c", "print('integration ok')"]],
    }


def _worker(task, directory, context):
    (directory / "result.txt").write_text("accepted", encoding="utf-8")
    return {"summary": "fixture worker"}


def _run(repo, run_dir, check):
    return Orchestrator(
        repo, _plan(check), run_dir, worker=_worker,
        worker_routes={"implementer": {"backend": "hermes", "executable": "hermes"}},
    ).execute()


def test_required_controller_check_records_revision_bound_artifact(tmp_path):
    repo = _repo(tmp_path / "repo")
    run_dir = tmp_path / "run"

    result = _run(repo, run_dir, ["{python}", "-c", "from pathlib import Path; assert Path('result.txt').read_text() == 'accepted'"])

    assert result["status"] == "complete"
    outcome = OutcomeStore(run_dir, result["run_id"]).read("verify", 1)["outcomes"][0]
    assert outcome["criterion_id"] == "result-created"
    assert outcome["verdict"] == "pass"
    assert outcome["observer"] == "controller"
    assert outcome["artifacts"][0]["revision"] == outcome["revision"]
    artifact = run_dir / outcome["artifacts"][0]["path"]
    observation = json.loads(artifact.read_text(encoding="utf-8"))
    assert observation["run_id"] == result["run_id"]
    assert observation["task_id"] == "verify"
    assert observation["attempt"] == 1
    assert observation["revision"] == outcome["revision"]
    assert "stdout" not in observation


def test_failed_required_controller_check_cannot_complete_strict_task(tmp_path):
    repo = _repo(tmp_path / "repo")
    run_dir = tmp_path / "run"

    result = _run(repo, run_dir, ["{python}", "-c", "raise SystemExit(7)"])

    assert result["status"] == "failed"
    outcome = OutcomeStore(run_dir, result["run_id"]).read("verify", 1)["outcomes"][0]
    assert outcome["verdict"] == "fail"
    assert outcome["observer"] == "controller"
