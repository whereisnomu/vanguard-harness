"""Interrupted actions retain uncertainty until their effects are established."""

import hashlib
import json

import pytest

from vanguard.dispatch_evidence import DispatchJournal, TaskDispatch
from vanguard.sessions import Session, UncertainAction


def session_at(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    return Session({"id": "task"}, work, {"run_dir": str(tmp_path / "run"), "spec": "test"}, [])


def test_unknown_effect_is_preserved_and_not_retried(tmp_path):
    session = session_at(tmp_path)
    session.start_tool({"id": "1", "function": {"name": "external_action", "arguments": "{}"}})
    with pytest.raises(UncertainAction):
        session.recover()
    assert session.data["inflight"]["call"]["id"] == "1"


@pytest.mark.parametrize("effect", [False, True])
def test_write_recovery_compares_observed_content(tmp_path, effect):
    session = session_at(tmp_path)
    call = {"id": "1", "function": {"name": "write_file", "arguments": json.dumps(
        {"path": "out.txt", "content": "new"})}}
    session.start_tool(call, after=hashlib.sha256(b"new").hexdigest())
    if effect:
        (session.directory / "out.txt").write_text("new", encoding="utf-8")
    session.recover()
    assert session.data["inflight"] is None
    assert bool(session.data["events"]) is effect


def test_only_allowed_unfinished_dispatches_are_reported(tmp_path):
    from vanguard.dispatch_evidence import unfinished_dispatches

    state = {"run_id": "a" * 12, "tasks": {"task": {"attempt": 1, "envelope_sha256": "scope"}}}
    journal = DispatchJournal(tmp_path, state)
    envelope = {"run_id": state["run_id"], "task_id": "task", "policy_version": 1,
                "allowed_tools": ["write_file"], "budgets": {"max_cost": None},
                "risk_tier": "low", "data_class": "public"}
    policy = TaskDispatch(journal, envelope, "scope", 1, False)
    completed = policy.begin("tool", tool="write_file")
    policy.finish(completed, "returned")
    pending = policy.begin("tool", tool="write_file")
    assert [row["correlation_id"] for row in unfinished_dispatches(journal.rows)] == [pending]
