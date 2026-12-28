import time

import pytest

from vanguard.budget import RunBudget
from vanguard.check_execution import check_key
from vanguard.process import git
from vanguard.run_budget import RunBudget as DeadlineBudget
from vanguard.runner import Orchestrator
from vanguard.sessions import WorkPaused
from vanguard.verification_reserve import VerificationReserve, check_identity, observed_progress


def test_persistent_reserve_uses_measured_checks_and_never_extends_budget(tmp_path):
    clock = [100.0]
    budget = RunBudget(tmp_path, {"max_seconds": 100}, clock=lambda: clock[0])
    reserve = VerificationReserve(tmp_path, fallback_seconds=20)
    checks = ["a", "b"]
    assert reserve.required(checks) == 40
    reserve.observe("a", 4, passed=True)
    reserve.observe("a", 8, passed=False)
    assert reserve.required(checks) == 30
    resumed = VerificationReserve(tmp_path, fallback_seconds=20)
    assert resumed.required(checks) == 30
    assert budget.repair_seconds(resumed.required(checks)) == 70
    clock[0] = 170
    with pytest.raises(WorkPaused):
        budget.repair_seconds(resumed.required(checks))
    clock[0] = 201
    with pytest.raises(WorkPaused):
        budget.repair_seconds(0)


def test_progress_requires_a_previously_failed_check_to_pass():
    failed = [{"code": 1, "output": "a"}, {"code": 1, "output": "b"}]
    assert not observed_progress(failed, [{"code": 1, "output": "changed"}, failed[1]])
    assert observed_progress(failed, [{"code": 0}, failed[1]])
    assert not observed_progress(failed, [{"code": 0}, {"code": 1}, {"code": 1}])
    assert not observed_progress(failed, [{"code": 0, "timeout": True}, failed[1]])


def test_failed_measurements_do_not_reduce_reserve(tmp_path):
    reserve = VerificationReserve(tmp_path, fallback_seconds=10)
    reserve.observe("a", 0.1, passed=False)
    assert reserve.required(["a"]) == 10
    reserve.observe("a", 30, passed=True)
    assert reserve.required(["a"]) == 37.5
    assert time.monotonic() > 0


def test_unknown_context_and_changed_inputs_never_share_check_identity():
    assert check_identity(["test"], None, "tool") is None
    assert check_identity(["test"], "env", None) is None
    assert len({check_identity(["test"], "env", "tool"),
                check_identity(["other"], "env", "tool"),
                check_identity(["test"], "other", "tool"),
                check_identity(["test"], "env", "other")}) == 4
    args = dict(phase="integration", revision="rev", cwd="cwd", argv=["test"],
                environment="env", oracle="oracle", toolchain="tool")
    keys = [check_key(**args)]
    for field in ("revision", "environment", "toolchain", "oracle"):
        keys.append(check_key(**{**args, field: "changed"}))
    assert len(set(keys)) == 5


def test_deadline_and_step_reserve_cannot_be_spent(tmp_path):
    deadline = DeadlineBudget.start(100, wall_time=100, monotonic=lambda: 0)
    assert deadline.available_after(35) == 65
    budget = RunBudget(tmp_path, {"max_steps": 3})
    budget.take("worker")
    assert budget.repair_seconds(0, required_steps=1) is None
    with pytest.raises(WorkPaused):
        budget.repair_seconds(0, required_steps=2)


def test_no_repair_call_when_only_acceptance_budget_remains(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    (repo / "README.md").write_text("fixture")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@localhost", "commit", "-m", "initial")
    check = ["{python}", "-c", "raise SystemExit(1)"]
    plan = {"version": 1, "name": "Budget", "spec": "Fix value",
            "tasks": [{"id": "fix", "title": "Fix", "prompt": "Fix",
                       "paths": ["value.txt"], "depends_on": [], "checks": [check]}],
            "integration_checks": [check]}
    calls = []

    def worker(task, directory, context):
        calls.append(1)
        (directory / "value.txt").write_text("wrong")
        return {"summary": "fixture"}

    result = Orchestrator(repo, plan, tmp_path / "run", worker=worker,
                          budget_settings={"max_seconds": 120, "verification_check_seconds": 100},
                          worker_routes={"implementer": {"backend": "codex",
                                                         "verified_repair_attempts": 2}}).execute()
    assert result["status"] == "paused"
    assert len(calls) == 1
