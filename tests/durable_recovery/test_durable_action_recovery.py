import subprocess
import sys

import pytest

from vanguard.action_recovery import ActionRecoveryStore, RecoveryBlocked
from vanguard.budget import RunBudget
from vanguard.evaluation import Evaluation
from vanguard.runner import Orchestrator
from vanguard.sessions import Session, UncertainAction

from test_controller_outcomes import _plan, _repo, _worker


REV = {"head": "a" * 40, "files_sha256": "b" * 64, "index_sha256": "c" * 64}


def test_interrupted_action_is_not_replayed_without_readback(tmp_path):
    store = ActionRecoveryStore(tmp_path, "task-check")
    action = store.begin(phase="acceptance", revision=REV, intent=["save"],
                         budget={"remaining_seconds": 30}, completed=["first"])
    with pytest.raises(RecoveryBlocked):
        ActionRecoveryStore(tmp_path, "task-check").begin(
            phase="acceptance", revision=REV, intent=["save"], budget={}, completed=[])
    assert store.reconcile(REV, lambda record: {"status": "unknown"})["status"] == "unknown"
    assert store.read()["pending"]["id"] == action
    assert store.reconcile(REV, lambda record: {"status": "not_applied"})["status"] == "not_applied"
    assert store.read()["pending"] is None


def test_revision_and_corrupt_checkpoint_fail_closed(tmp_path):
    store = ActionRecoveryStore(tmp_path, "task-check")
    store.begin(phase="check", revision=REV, intent=["test"], budget={}, completed=[])
    with pytest.raises(RecoveryBlocked):
        store.reconcile({**REV, "head": "d" * 40}, lambda record: {"status": "not_applied"})
    store.path.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError):
        store.read()
    store.path.write_text("null", encoding="utf-8")
    with pytest.raises(ValueError):
        store.read()


def test_process_death_after_effect_requires_reconciliation(tmp_path):
    script = """
import os, pathlib, sys
from vanguard.action_recovery import ActionRecoveryStore
root = pathlib.Path(sys.argv[1])
rev = {"head": "a" * 40, "files_sha256": "b" * 64, "index_sha256": "c" * 64}
ActionRecoveryStore(root, "save").begin(phase="save", revision=rev, intent=["save"], budget={}, completed=[])
(root / "effect").write_text("saved")
os._exit(7)
"""
    result = subprocess.run([sys.executable, "-B", "-c", script, str(tmp_path)])
    assert result.returncode == 7
    store = ActionRecoveryStore(tmp_path, "save")
    observed = store.reconcile(REV, lambda record: {
        "status": "applied", "result": {"code": 0}
    } if (tmp_path / "effect").read_text() == "saved" else {"status": "unknown"})
    assert observed["status"] == "applied"
    assert store.read()["pending"] is None
    assert (tmp_path / "effect").read_text() == "saved"


def test_controller_never_repeats_uncertain_check(tmp_path, monkeypatch):
    repo = _repo(tmp_path / "repo")
    root = tmp_path / "run"
    root.mkdir()
    argv = ["fixture-check"]
    controller = Orchestrator(repo, _plan(argv), root, _worker)
    controller.state = {"tasks": {}}
    controller.budget = RunBudget(root)
    controller.evaluation = Evaluation(root, "fixture")
    calls = []

    def interrupted(*args):
        calls.append("effect")
        raise OSError("process stopped after effect")

    monkeypatch.setattr(controller, "run_check_command", interrupted)
    key = ("verify", 1)
    with pytest.raises(OSError):
        controller.observe_check(key, "acceptance", 0, argv, repo)
    with pytest.raises(UncertainAction):
        controller.observe_check(key, "acceptance", 0, argv, repo)
    controller.check_reconciler = lambda directory, action, args: {
        "status": "applied", "result": {"code": 0, "timeout": False, "output": "observed"}}
    result = controller.observe_check(key, "acceptance", 0, argv, repo)
    assert result["output"] == "observed"
    assert calls == ["effect"]


def test_worker_reconciles_check_only_with_matching_revision(tmp_path):
    repo = _repo(tmp_path / "repo")
    call = {"id": "call", "function": {"name": "run_check", "arguments": '{"index": 0}'}}
    context = {"spec": "Check", "run_dir": str(tmp_path / "run"),
               "recovery_context": lambda: {"budget": {"steps_used": 2}, "completed": ["first"]}}
    session = Session({"id": "verify"}, repo, context, [])
    session.data["pending"] = [{"call": call}]
    session.start_tool(call)
    assert session.data["inflight"]["recovery"]["completed"] == ["first"]
    with pytest.raises(UncertainAction):
        Session({"id": "verify"}, repo, context, []).recover()
    context["reconcile_action"] = lambda *args: {
        "status": "applied", "result": {"code": 0, "timeout": False, "output": "observed"}}
    (repo / "README.md").write_text("changed", encoding="utf-8")
    with pytest.raises(UncertainAction):
        Session({"id": "verify"}, repo, context, []).recover()
    (repo / "README.md").write_text("Fixture project\n", encoding="utf-8")
    restored = Session({"id": "verify"}, repo, context, [])
    restored.recover()
    assert restored.data["recovery_history"][-1]["status"] == "confirmed"
    assert not restored.data["pending"]
