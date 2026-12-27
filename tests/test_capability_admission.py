"""Strict task capability requirements are admitted before worker execution."""

import pytest

from vanguard.process import git
from vanguard.runner import Orchestrator

from test_runner import task as legacy_task, worker as fixture_worker


@pytest.fixture
def repo(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    git(project, "init", "-b", "main")
    (project / "README.md").write_text("Fixture project\n", encoding="utf-8")
    git(project, "add", ".")
    git(project, "-c", "user.name=Test", "-c", "user.email=test@localhost", "commit", "-m", "initial")
    return project


def strict_plan(requirement):
    t = legacy_task("browser-check")
    t.update({
        "requires": [requirement],
        "outcomes": [{"id": "checked", "criterion": "Browser check completes", "required": True}],
        "verification": [{"outcome_id": "checked", "check_index": 0}],
        "execution_budget": {"worker_seconds": 900, "max_new_attempts": 2},
    })
    plan = {
        "version": 1, "plan_contract": "outcomes-v1", "name": "Capability admission",
        "spec": "Admit only tasks supported by their effective role route.",
        "tasks": [t], "integration_checks": [["{python}", "-c", "print('ok')"]],
    }
    return plan


def test_unsupported_strict_capability_blocks_before_worker_call(repo, tmp_path):
    calls = []

    def spy(task, directory, context):
        calls.append(task["id"])
        return fixture_worker(task, directory, context)

    result = Orchestrator(
        repo, strict_plan("local_browser"), tmp_path / "run", worker=spy,
        worker_routes={"implementer": {"backend": "hermes", "local_browser": False}},
    ).execute()

    assert calls == []
    assert result["tasks"]["browser-check"]["status"] == "blocked"
    assert "local_browser" in result["tasks"]["browser-check"]["error"]
    assert result["tasks"]["browser-check"]["capability_admission"]["decision"] == "block"


def test_unknown_strict_capability_blocks_without_execution_fallback(repo, tmp_path):
    calls = []

    def spy(task, directory, context):
        calls.append(task["id"])
        return fixture_worker(task, directory, context)

    result = Orchestrator(
        repo, strict_plan("vision"), tmp_path / "run", worker=spy,
        worker_routes={"implementer": {"backend": "future-backend"}},
    ).execute()

    assert calls == []
    assert result["tasks"]["browser-check"]["status"] == "blocked"
    assert result["tasks"]["browser-check"]["capability_admission"]["decision"] == "block"
    assert result["tasks"]["browser-check"]["capability_admission"]["requirements"]["vision"]["status"] == "unknown"


def test_codex_browser_skill_is_an_effective_task_capability(repo, tmp_path):
    calls = []

    def spy(task, directory, context):
        calls.append(task["id"])
        return fixture_worker(task, directory, context)

    plan = strict_plan("local_browser")
    plan["tasks"][0]["skills"] = ["vanguard-fast-browser"]
    result = Orchestrator(
        repo, plan, tmp_path / "run", worker=spy,
        worker_routes={"implementer": {"backend": "codex"}},
    ).execute()

    assert calls == ["browser-check"]
    assert result["tasks"]["browser-check"]["capability_admission"]["decision"] == "allow"


def test_admission_uses_effective_role_route_and_allows_supported_requirements(repo, tmp_path):
    calls = []

    def spy(task, directory, context):
        calls.append(task["id"])
        return fixture_worker(task, directory, context)

    plan = strict_plan("files")
    plan["tasks"][0]["requires"].append("terminal")
    result = Orchestrator(
        repo, plan, tmp_path / "run", worker=spy,
        worker_routes={"implementer": {"backend": "hermes", "executable": "hermes", "home": "x"}},
        runtime={"selected": {"backend": "future-default"}},
    ).execute()

    admission = result["tasks"]["browser-check"]["capability_admission"]
    assert calls == ["browser-check"]
    assert admission["decision"] == "allow"
    assert admission["backend"] == "hermes"
    assert all(value["status"] == "available" for value in admission["requirements"].values())
