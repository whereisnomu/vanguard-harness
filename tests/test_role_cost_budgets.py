from threading import Lock

import pytest

from vanguard.budget import validate_budget
from vanguard.dispatch_evidence import TaskDispatch
from vanguard.sessions import WorkPaused


class Journal:
    def __init__(self):
        self.lock = Lock()
        self.rows = []

    def append(self, row):
        self.rows.append(row)


def dispatch(journal, task, role_tasks, limit):
    envelope = {"run_id": "run", "task_id": task, "policy_version": 1, "allowed_tools": [],
                "budgets": {"max_cost": None}, "risk_tier": "low", "data_class": "public"}
    return TaskDispatch(journal, envelope, "hash", 1, False,
                        role_cost_limit=limit, role_task_ids=role_tasks)


def test_role_cost_limit_is_validated():
    assert validate_budget({"role_max_cost": {"researcher": 1.5}})["role_max_cost"]["researcher"] == 1.5
    for value in ({"other": 1}, {"reviewer": 0}, {"reviewer": float("nan")}, {"reviewer": True}):
        with pytest.raises(ValueError):
            validate_budget({"role_max_cost": value})


def test_role_cost_is_shared_across_tasks_and_unknown_blocks():
    journal = Journal()
    first = dispatch(journal, "one", {"one", "two"}, 2)
    second = dispatch(journal, "two", {"one", "two"}, 2)
    other = dispatch(journal, "three", {"three"}, 2)
    call = first.begin("model", billable=True)
    first.finish(call, "returned", {"total_tokens": 10, "cost_usd": 2}, billable=True)
    with pytest.raises(WorkPaused, match="(?i)role cost"):
        second.begin("model", billable=True)
    call = other.begin("model", billable=True)
    other.finish(call, "returned", billable=True)
    with pytest.raises(WorkPaused, match="(?i)role cost"):
        other.begin("model", billable=True)


def test_runner_applies_role_budget_across_dependencies(tmp_path, monkeypatch):
    from test_runner import contract, task

    from vanguard.launcher import create_project
    from vanguard.runner import Orchestrator

    repo = create_project(tmp_path / "repo")
    root = tmp_path / "run"
    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "1")
    calls = []

    def worker(item, directory, context):
        context["dispatch_policy"].invoke(
            "model", lambda: (calls.append(item["id"]), {"total_tokens": 1, "cost_usd": 1}),
            billable=True, model_usage=True,
        )
        (directory / (item["id"] + ".txt")).write_text("ok", encoding="utf-8")
        return {"summary": "fixture"}

    plan = contract([task("one"), task("two", ["one"])])
    result = Orchestrator(repo, plan, root, worker, runtime={"selected": {"backend": "local"}},
                          worker_routes={"implementer": {"backend": "local"}},
                          budget_settings={"role_max_cost": {"implementer": 1}}).execute()
    assert calls == ["one"]
    assert result["tasks"]["one"]["status"] == "merged"
    assert result["tasks"]["two"]["status"] == "paused"
    from vanguard.budget import budget_report

    report = budget_report(root)
    assert report["roles"]["implementer"]["known_usd"] == 1
    assert report["roles"]["implementer"]["limit_usd"] == 1
    assert report["roles"]["implementer"]["status"] == "exhausted"
