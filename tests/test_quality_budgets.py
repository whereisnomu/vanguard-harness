import pytest

from vanguard.budget import RunBudget, request_stop
from vanguard.quality import compare_benchmarks, changed_coverage, validate_quality
from vanguard.sessions import WorkPaused


def test_budget_persists_steps_and_stop_can_be_resumed(tmp_path):
    budget = RunBudget(tmp_path, {"max_steps": 3})
    budget.take("worker")
    request_stop(tmp_path)
    with pytest.raises(WorkPaused, match="stop"):
        budget.take("check")
    resumed = RunBudget(tmp_path, {"max_steps": 3}, resume=True)
    resumed.take("check")
    resumed.take("check")
    with pytest.raises(WorkPaused, match="step"):
        resumed.take("check")
    with pytest.raises(ValueError, match="changed"):
        RunBudget(tmp_path, {"max_steps": 4}, resume=True)


def test_budget_deadline_survives_resume(tmp_path):
    now = [100.0]
    budget = RunBudget(tmp_path, {"max_seconds": 5}, clock=lambda: now[0])
    assert budget.remaining() == 5
    now[0] = 106
    resumed = RunBudget(tmp_path, {"max_seconds": 5}, resume=True, clock=lambda: now[0])
    with pytest.raises(WorkPaused, match="time"):
        resumed.take("worker")


def test_changed_coverage_and_benchmark_thresholds():
    coverage = {"files": {"src/a.py": {"executed_lines": [2, 3], "missing_lines": [4]}}}
    report = changed_coverage({"src/a.py": {3, 4, 5}}, coverage, [" .py".strip()])
    assert report["covered"] == 1 and report["total"] == 2 and report["percent"] == 50
    assert compare_benchmarks({"latency": 10}, {"latency": 12}, {"latency": 0.1})["ok"] is False
    assert compare_benchmarks({"latency": 10}, {"latency": 10.5}, {"latency": 0.1})["ok"]


def test_quality_rejects_invalid_commands():
    with pytest.raises(ValueError):
        validate_quality({"task_checks": [{"name": "lint", "argv": "ruff check"}]})


def test_running_process_can_be_stopped_and_stdin_is_sent(tmp_path):
    import sys
    import threading

    from vanguard.process import run

    stopped = threading.Event()
    timer = threading.Timer(0.5, stopped.set)
    timer.start()
    try:
        result = run([sys.executable, "-c", "import time; time.sleep(20)"], tmp_path,
                     timeout=10, cancel=stopped.is_set)
    finally:
        timer.cancel()
    assert result["cancelled"] and result["code"] == 130
    result = run([sys.executable, "-c", "import sys; print(sys.stdin.read())"], tmp_path,
                 input_text="hello", cancel=lambda: False)
    assert result["code"] == 0 and result["output"].strip() == "hello"


def test_run_cost_budget_blocks_unknown_prior_spend():
    from threading import Lock

    from vanguard.dispatch_evidence import TaskDispatch

    class Journal:
        def __init__(self):
            self.lock = Lock()
            self.rows = []

        def append(self, row):
            self.rows.append(row)

    journal = Journal()
    envelope = {"run_id": "run", "task_id": "one", "policy_version": 1, "allowed_tools": [],
                "budgets": {"max_cost": None}, "risk_tier": "low", "data_class": "public"}
    dispatch = TaskDispatch(journal, envelope, "hash", 1, False, run_cost_limit=1)
    correlation = dispatch.begin("model", billable=True)
    dispatch.finish(correlation, "returned", billable=True)
    with pytest.raises(WorkPaused, match="cost"):
        dispatch.begin("model", billable=True)


def test_stop_after_worker_resumes_without_repeating_worker(tmp_path):
    from vanguard.launcher import create_project
    from vanguard.runner import Orchestrator

    repo = create_project(tmp_path / "repo")
    root = tmp_path / "run"
    plan = {"version": 1, "name": "stop", "spec": "Create a file",
            "tasks": [{"id": "one", "title": "Create", "prompt": "Create",
                       "paths": ["a.txt"], "checks": [["{python}", "-c", "assert open('a.txt').read() == 'ok'"]]}],
            "integration_checks": [["git", "diff", "--check"]]}
    calls = []

    def worker(task, directory, context):
        calls.append(task["id"])
        (directory / "a.txt").write_text("ok", encoding="utf-8")
        request_stop(root)
        return {"summary": "done"}

    first = Orchestrator(repo, plan, root, worker).execute()
    assert first["status"] == "paused"
    resumed = Orchestrator(repo, plan, root, worker, resume=True).execute()
    assert resumed["status"] == "complete"
    assert calls == ["one"]


def test_controller_runs_project_evals_and_changed_coverage(tmp_path):
    import json

    from vanguard.launcher import create_project
    from vanguard.process import git
    from vanguard.runner import Orchestrator

    repo = create_project(tmp_path / "repo")
    (repo / "evals.json").write_text(json.dumps({
        "version": 1, "cases": [{"id": "skill", "kind": "skill", "argv": ["git", "diff", "--check"]}],
    }), encoding="utf-8")
    (repo / "baseline.json").write_text('{"latency": 10}', encoding="utf-8")
    git(repo, "add", "evals.json", "baseline.json")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@localhost", "commit", "-m", "evals")
    plan = {"version": 1, "name": "quality", "spec": "Create a module",
            "tasks": [{"id": "one", "title": "Create", "prompt": "Create",
                       "paths": ["a.py"], "checks": [["git", "diff", "--check"]]}],
            "integration_checks": [["git", "diff", "--check"]]}

    def worker(task, directory, context):
        (directory / "a.py").write_text("value = 1\n", encoding="utf-8")
        return {"summary": "done"}

    coverage = ["{python}", "-c",
                "import json,sys; json.dump({'files': {'a.py': {'executed_lines': [1], "
                "'missing_lines': []}}}, open(sys.argv[1], 'w'))", "{coverage_file}"]
    result = Orchestrator(repo, plan, tmp_path / "run", worker, quality_settings={
        "eval_manifest": "evals.json", "coverage": {"argv": coverage, "minimum": 100},
        "benchmarks": [{"name": "latency", "baseline": "baseline.json",
                        "argv": ["{python}", "-c",
                                 "import sys; open(sys.argv[1], 'w').write('{\"latency\": 11}')",
                                 "{benchmark_file}"],
                        "max_regression": {"latency": 0.2}}],
    }).execute()
    assert result["status"] == "complete"
    assert result["quality"][0]["kind"] == "skill"
    assert result["quality"][1]["coverage"]["percent"] == 100
    assert result["quality"][2]["metrics"]["latency"]["ok"]
