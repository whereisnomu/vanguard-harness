"""Independent release checks at the public controller and recovery boundaries."""

import pytest

from vanguard import handoffs
from vanguard.action_recovery import ActionRecoveryStore, RecoveryBlocked
from vanguard.app_runtime import AppRuntime
from vanguard.auxiliary_routing import AuxiliaryRouter, Route
from vanguard.budget import RunBudget
from vanguard.memory import Memory
from vanguard.sessions import WorkPaused
from vanguard.user_presence import Presence, PresenceSignals
from vanguard.windows_automation import DesktopGrant, WindowTarget, WindowsAutomation


def test_missing_or_stale_browser_observation_cannot_pass(tmp_path):
    binding = dict(task_id="release", attempt=1, criterion_id="theme", expected="dark",
                   revision={"head": "a" * 40, "files_sha256": "b" * 64, "index_sha256": "c" * 64})
    for probe in (None, lambda directory, **request: {**request, "attempt": 0,
                                                      "observed": "dark", "verdict": "pass"}):
        result = AppRuntime.verify_browser(tmp_path, "review", tmp_path, probe, binding=binding,
                                           command_ok=True, worker_verdict="pass")
        assert result["verdict"] != "pass"


def test_user_return_stops_further_input_and_requires_reconciliation():
    signals = iter([PresenceSignals(600, False, False, False), PresenceSignals(0, False, False, False)])
    calls = []
    target = WindowTarget(123, 456, "123456")
    desktop = WindowsAutomation(Presence(lambda: next(signals)), DesktopGrant(target, frozenset({"save"})),
                                backend=lambda *args: calls.append(args) or {"status": "invoked"})
    outcome = desktop.invoke(target, "save")
    assert len(calls) == 1
    assert outcome["status"] == "paused" and outcome["reconcile"]


def test_unknown_action_is_never_repeated_or_moved_to_another_revision(tmp_path):
    rev = {"head": "a" * 40, "files_sha256": "b" * 64, "index_sha256": "c" * 64}
    store = ActionRecoveryStore(tmp_path, "save")
    store.begin(phase="save", revision=rev, intent={"save": True}, budget={}, completed=[])
    assert store.reconcile(rev, lambda action: {"status": "unknown"})["status"] == "unknown"
    with pytest.raises(RecoveryBlocked):
        store.begin(phase="save", revision=rev, intent={}, budget={}, completed=[])
    with pytest.raises(RecoveryBlocked):
        store.reconcile({**rev, "head": "d" * 40}, lambda action: {"status": "not_applied"})
    assert store.read()["pending"] is not None


def test_budget_reserve_prevents_another_repair(tmp_path):
    budget = RunBudget(tmp_path, {"max_steps": 2})
    budget.take("worker")
    with pytest.raises(WorkPaused):
        budget.repair_seconds(0, required_steps=1)
    budget.take("check")
    with pytest.raises(WorkPaused):
        budget.take("worker")


def test_memory_does_not_promote_unreviewed_learning(tmp_path):
    memory = Memory(tmp_path / "memory.db")
    with pytest.raises(ValueError):
        memory.put("learning-v1:unreviewed", "project", "untrusted", "evidence")
    assert memory.recall_verified_learning("project", "a" * 64) == []
    assert memory.recall_verified_learning("other", "a" * 64) == []


def test_auxiliary_route_cannot_cross_the_data_boundary():
    calls = []
    baseline = Route("base", "1", "local", lambda text: "check", lambda text, rows: [])
    candidate = Route("candidate", "1", "remote", lambda text: calls.append(text), lambda text, rows: [])
    router = AuxiliaryRouter("project", baseline, candidate)
    assert not router.qualify([{"id": "1", "kind": "classify", "input": "private", "expected": "check"}])["enabled"]
    assert router.classify("project", "private", "check") == "check"
    assert calls == []


def test_failed_command_does_not_open_a_browser(tmp_path):
    calls = []
    binding = dict(task_id="release", attempt=1, criterion_id="theme", expected="dark",
                   revision={"head": "a" * 40, "files_sha256": "b" * 64, "index_sha256": "c" * 64})
    result = AppRuntime.verify_browser(
        tmp_path, "review", tmp_path, lambda *args, **kwargs: calls.append(kwargs),
        binding=binding, command_ok=False, worker_verdict="pass",
    )
    assert result["verdict"] == "fail" and calls == []


def test_project_memory_returns_only_the_requested_project(tmp_path):
    memory = Memory(tmp_path / "memory.db")
    first, second = str(tmp_path / "first"), str(tmp_path / "second")
    memory.put("first-fact", first, "first project canary", "first evidence")
    memory.put("second-fact", second, "second project canary", "second evidence")
    assert [row["content"] for row in memory.search(first)] == ["first project canary"]
    assert [row["content"] for row in memory.search(second)] == ["second project canary"]
    assert memory.search(str(tmp_path / "third")) == []


def test_handoff_preserves_criteria_and_rejects_a_changed_goal(tmp_path):
    revision = {"head": "a" * 40, "files_sha256": "b" * 64, "index_sha256": "c" * 64}
    criteria = [{"id": "save", "status": "fail"}]
    record = handoffs.create(
        spec="review", goal_sha256="d" * 64, task_id="review", attempt=1,
        criteria=criteria, verified_revision=revision, changed_artifacts=["app.py"],
        blockers=["check-pending"], next_action="rerun", capabilities=["files"],
        continuation_kind="fresh_invocation",
    )
    store = handoffs.HandoffStore(tmp_path, "0123456789ab")
    context = dict(current_spec="review", current_revision=revision, current_goal_sha256="d" * 64)
    store.save("review", 1, record, **context)
    restored = store.read("review", 1, **context)
    assert restored["criteria"] == criteria and restored["verified_revision"] == revision
    changed = store.read("review", 1, **{**context, "current_goal_sha256": "e" * 64})
    assert changed["stale"] and "stale-goal" in changed["blockers"]
