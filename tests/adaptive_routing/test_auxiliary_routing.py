import json

import pytest

from vanguard.auxiliary_routing import AuxiliaryRouter, Route
from vanguard.retry_strategy import RetryStrategy

from test_verified_repair_loop import project as project
from vanguard.runner import Orchestrator


def route(name, boundary="local", classify=lambda text: "check", search=lambda query, rows: [r["id"] for r in rows]):
    return Route(name, "v1", boundary, classify, search)


CASES = [
    {"id": "case-a", "kind": "classify", "input": "assert failed", "expected": "check"},
    {"id": "case-b", "kind": "search", "input": "cache", "rows": [{"id": "a"}, {"id": "b"}],
     "expected": ["a", "b"]},
]


def test_unqualified_and_cross_boundary_routes_never_receive_project_data():
    calls = []
    router = AuxiliaryRouter("project", route("base"), route("other", "remote", lambda text: calls.append(text)))
    assert router.qualify(CASES)["enabled"] is False
    assert router.classify("project", "private", "check") == "check"
    assert not calls


def test_quality_regression_or_unknown_cost_keeps_baseline():
    bad = AuxiliaryRouter("project", route("base"), route("bad", classify=lambda text: "environment"))
    assert bad.qualify(CASES)["enabled"] is False
    assert bad.classify("project", "assert", "check") == "check"


def test_measured_route_falls_back_on_failure_and_invalid_search():
    def broken(text):
        if text == "runtime":
            raise TimeoutError()
        return "check"

    def search(query, rows):
        return [r["id"] for r in rows] if query == "cache" else ["invented"]

    router = AuxiliaryRouter("project", route("base"), route("candidate", classify=broken, search=search))
    report = router.qualify(CASES, measurements={"baseline": {"seconds": 2, "cost": 1},
                                                  "candidate": {"seconds": 1, "cost": 1}})
    assert report["enabled"] and report["candidate"]["correct"] == 2
    assert router.classify("project", "runtime", "check") == "check"
    rows = [{"id": "a"}, {"id": "b"}]
    assert router.rank("project", "runtime", rows) == rows
    assert router.classify("another-project", "private", "check") == "check"


def test_repeated_failure_changes_hypothesis_then_stops():
    strategy = RetryStrategy()
    first = strategy.decide([{"code": 1, "output": "same"}], [])
    second = strategy.decide([{"code": 1, "output": "same"}], [first])
    assert first["hypothesis"] != second["hypothesis"]
    third = strategy.decide([{"code": 1, "output": "same"}], [first, second])
    assert third["retry"] is False
    assert strategy.decide([{"code": 1, "output": "different"}], [first, second])["retry"]


@pytest.mark.parametrize("measurements", [None, {"baseline": {"seconds": 1, "cost": 1},
                                                 "candidate": {"seconds": 1, "cost": None}}])
def test_no_measured_gain_keeps_baseline(measurements):
    router = AuxiliaryRouter("project", route("base"), route("candidate"))
    assert router.qualify(CASES, measurements=measurements)["enabled"] is False


def test_controller_stops_repeated_failure_with_saved_hypotheses(project):  # noqa: F811
    repo, plan, run = project
    calls = []

    def worker(task, directory, context):
        calls.append(context.get("repair_index", 0))
        (directory / "value.txt").write_text("wrong", encoding="utf-8")
        return {"summary": "fixture"}

    result = Orchestrator(repo, plan, run, worker=worker,
                          worker_routes={"implementer": {"backend": "codex", "verified_repair_attempts": 3}}).execute()
    assert result["status"] == "failed"
    assert calls == [0, 1, 2]
    evidence = json.loads((run / "evidence/value-1.json").read_text(encoding="utf-8"))
    assert evidence["retry_stopped"]["reason"] == "no_new_hypothesis"
