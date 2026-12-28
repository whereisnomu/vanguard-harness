"""A failed read route can only use a separately authorized alternative."""

import json

import pytest

from vanguard.agents import LocalWorker
from vanguard.dispatch_evidence import DispatchJournal, DispatchStopped, TaskDispatch
from vanguard.sessions import Session


def setup(tmp_path, tools):
    directory = tmp_path / "work"
    directory.mkdir()
    task = {"id": "task", "paths": ["src/"]}
    session = Session(task, directory, {"run_dir": str(tmp_path / "run"), "spec": "test"}, [])
    session.data["pending"] = [{"id": "1", "function": {
        "name": "search_code", "arguments": json.dumps({"query": "needle"})}}]
    state = {"run_id": "a" * 12, "tasks": {"task": {"attempt": 1, "envelope_sha256": "scope"}}}
    envelope = {"run_id": state["run_id"], "task_id": "task", "policy_version": 1,
                "allowed_tools": tools, "budgets": {"max_cost": None},
                "risk_tier": "low", "data_class": "public"}
    journal = DispatchJournal(tmp_path, state)
    return directory, task, session, journal, TaskDispatch(journal, envelope, "scope", 1, False)


def test_search_failure_uses_freshly_authorized_scoped_listing(tmp_path, monkeypatch):
    directory, task, session, journal, policy = setup(tmp_path, ["search_code", "list_files"])
    worker = LocalWorker(None)
    calls = []

    def dispatch(name, *args):
        calls.append(name)
        if name == "search_code":
            raise OSError("search unavailable")
        return {"files": ["src/a.py"]}

    monkeypatch.setattr(worker, "dispatch", dispatch)
    worker.execute_pending(task, directory, {"dispatch_policy": policy}, session, lambda: None)
    assert calls == ["search_code", "list_files"]
    decisions = [row for row in journal.rows if row["kind"] == "decision"]
    assert [row["tool"] for row in decisions] == calls
    assert all(row["decision"] == "allow" for row in decisions)
    assert session.data["events"][0]["result"]["fallback_from"] == "search_code"


def test_no_authorized_alternative_stops_without_dispatch(tmp_path, monkeypatch):
    directory, task, session, journal, policy = setup(tmp_path, ["search_code"])
    worker = LocalWorker(None)
    calls = []

    def dispatch(name, *args):
        calls.append(name)
        raise OSError("search unavailable")

    monkeypatch.setattr(worker, "dispatch", dispatch)
    with pytest.raises(DispatchStopped, match="alternative"):
        worker.execute_pending(task, directory, {"dispatch_policy": policy}, session, lambda: None)
    assert calls == ["search_code"]


def test_denied_primary_never_uses_alternative(tmp_path, monkeypatch):
    directory, task, session, journal, policy = setup(tmp_path, ["list_files"])
    worker = LocalWorker(None)
    monkeypatch.setattr(worker, "dispatch", lambda *args: pytest.fail("denied action ran"))
    with pytest.raises(DispatchStopped):
        worker.execute_pending(task, directory, {"dispatch_policy": policy}, session, lambda: None)
    assert all(row.get("decision") != "allow" for row in journal.rows)
