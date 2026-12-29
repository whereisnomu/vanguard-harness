import hashlib
import json
from copy import deepcopy

import pytest

from vanguard.goals import GoalStore
from vanguard.launcher import create_project
from vanguard.plan_revision import prepare_revision
from vanguard.process import git
from vanguard.runner import Orchestrator
from vanguard.storage import save_json


@pytest.fixture
def parent_goal(tmp_path):
    repo = create_project(tmp_path / "project")
    root = tmp_path / "harness" / ".vanguard"
    store = GoalStore(root / "goals")
    goal = store.create(repo, "Add export")
    plan = {"version": 1, "name": "Export", "spec": "Create a file",
            "tasks": [{"id": "one", "title": "Create", "prompt": "Create file",
                       "paths": ["one.txt"], "checks": [["git", "diff", "--check"]]}],
            "integration_checks": [["git", "diff", "--check"]],
            "risk_review": {"risk": "low", "human_gate_required": False},
            "goal": {"objective": "Export", "success_criteria": ["Export works"],
                     "status": "active", "next_action": "one", "source": "planner"}}
    plan = store.bind_plan(goal["id"], repo, plan)
    store.record_run(repo, plan["goal"], "parent-run")
    store.record_run(repo, {**plan["goal"], "status": "failed", "next_action": "inspect"}, "parent-run")
    parent = root / "jobs" / "a1b2c3d4e5f6"
    save_json(parent / "plan.json", plan)
    save_json(parent / "lifecycle.json", {
        "repo": str(repo), "base_head": git(repo, "rev-parse", "HEAD"),
        "plan_sha256": hashlib.sha256((parent / "plan.json").read_bytes()).hexdigest(),
    })
    return repo, store, goal, plan, parent


def test_revision_keeps_parent_goal_and_can_start_its_own_run(tmp_path, parent_goal):
    repo, store, goal, plan, parent = parent_goal
    candidate = deepcopy(plan)
    candidate["spec"] = "Create a file with export validation"
    _, revised = prepare_revision(parent, candidate, "Observed failure", ["test:42"])
    child_id = revised["goal"]["id"]
    assert child_id != goal["id"]
    assert store.get(child_id, repo)["parent_goal_id"] == goal["id"]
    assert revised["goal"]["objective"] == "Add export"
    def worker(task, directory, context):
        (directory / "one.txt").write_text("ok", encoding="utf-8")
        return {"summary": "Fixture worker"}

    result = Orchestrator(repo, revised, tmp_path / "run", worker, goal_store=store).execute()
    assert result["status"] == "complete"
    assert store.get(child_id, repo)["run_id"] == result["run_id"]
    assert store.get(child_id, repo)["status"] == "completed"
    assert store.get(goal["id"], repo)["run_id"] == "parent-run"
    assert store.get(goal["id"], repo)["status"] == "failed"
    with pytest.raises(ValueError, match="Goal does not match"):
        store.record_run(repo, plan["goal"], "unrelated-run")


def test_revision_rejects_replacing_the_user_goal(parent_goal):
    repo, store, goal, plan, parent = parent_goal
    candidate = deepcopy(plan)
    candidate["goal"]["objective"] = "Unrelated work"
    with pytest.raises(ValueError, match="cannot replace"):
        prepare_revision(parent, candidate, "Changed scope", ["test:42"])
    assert store.get(goal["id"], repo)["status"] == "failed"


def test_cli_revision_forks_the_goal(tmp_path, parent_goal):
    from vanguard.cli import main

    repo, store, goal, plan, parent = parent_goal
    config = store.directory.parent.parent / "harness.toml"
    config.write_text('default_profile = "local"\n[profiles.local]\nbackend = "local"\n', encoding="utf-8")
    candidate = deepcopy(plan)
    candidate["goal"]["success_criteria"] = ["Export works", "Errors are reported"]
    candidate_path = tmp_path / "candidate.json"
    save_json(candidate_path, candidate)
    out = tmp_path / "revised.json"
    assert main(["--config", str(config), "revise-plan", "--parent", str(parent / "plan.json"),
                 "--candidate", str(candidate_path), "--reason", "New evidence",
                 "--evidence", "test:42", "--out", str(out)]) == 0
    child = json.loads(out.read_text(encoding="utf-8"))["goal"]
    assert child["id"] != goal["id"]
    assert store.get(child["id"], repo)["parent_goal_id"] == goal["id"]
    assert child["success_criteria"] == candidate["goal"]["success_criteria"]
    store.record_run(repo, child, "cli-run")
