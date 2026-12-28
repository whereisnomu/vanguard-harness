"""Acceptance must account for unfinished and altered dispatch evidence."""

import json

from vanguard.dispatch_evidence import DispatchJournal, TaskDispatch
import pytest

from vanguard.reconciliation import _Report, _check_dispatch, candidate_dispatch, dispatch_resume_blocker
from vanguard.sessions import Session, UncertainAction


def test_uncommitted_redacted_reframe_remains_uncertain(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    task = {"id": "task"}
    context = {"run_dir": str(tmp_path / "run"), "spec": "fixture"}
    session = Session(task, work, context, [])
    session.start_tool({"id": "1", "function": {"name": "reframe", "arguments": '{"fact":"secret"}'}})
    resumed = Session(task, work, context, [])
    with pytest.raises(UncertainAction):
        resumed.recover()
    assert resumed.data["inflight"]["call"]["id"] == "1"


def setup_journal(root):
    state = {"run_id": "a" * 12, "tasks": {"task": {
        "attempt": 1, "status": "running", "envelope_sha256": "scope"}}}
    envelope = {"run_id": state["run_id"], "task_id": "task", "policy_version": 1,
                "allowed_tools": ["write_file"], "budgets": {"max_cost": None},
                "risk_tier": "low", "data_class": "public"}
    journal = DispatchJournal(root, state)
    state["dispatch_journal_version"] = 1
    return state, envelope, journal, TaskDispatch(journal, envelope, "scope", 1, False)


def test_unfinished_nonbillable_write_requires_review(tmp_path):
    state, envelope, journal, policy = setup_journal(tmp_path)
    policy.begin("tool", tool="write_file")
    report = _Report(tmp_path)
    _check_dispatch(report, state, {"task": envelope})
    assert report.data["decision"] != "safe_to_continue"
    assert any(f["reason"] == "dispatch_decision_unfinished" for f in report.data["findings"])


def test_result_without_decision_is_rejected(tmp_path):
    state, envelope, journal, policy = setup_journal(tmp_path)
    correlation = policy.begin("tool", tool="write_file")
    policy.finish(correlation, "returned")
    rows = journal.path.read_text(encoding="utf-8").splitlines()
    journal.path.write_text(rows[1] + "\n", encoding="utf-8")
    report = _Report(tmp_path)
    _check_dispatch(report, state, {"task": envelope})
    assert report.data["decision"] != "safe_to_continue"


def test_foreign_scope_is_rejected(tmp_path):
    state, envelope, journal, policy = setup_journal(tmp_path)
    correlation = policy.begin("tool", tool="write_file")
    policy.finish(correlation, "returned")
    rows = [json.loads(line) for line in journal.path.read_text(encoding="utf-8").splitlines()]
    rows[0]["scope"]["envelope_sha256"] = "other"
    journal.path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    report = _Report(tmp_path)
    _check_dispatch(report, state, {"task": envelope})
    assert report.data["decision"] == "blocked"


def test_candidate_rejects_removed_complete_action_even_when_journal_is_well_formed(tmp_path):
    state, envelope, journal, policy = setup_journal(tmp_path)
    worker = policy.begin("worker")
    action = policy.begin("tool", tool="write_file")
    policy.finish(action, "returned")
    policy.finish(worker, "returned")
    fingerprint = candidate_dispatch(tmp_path, state, "task", 1, envelope)
    rows = journal.path.read_text(encoding="utf-8").splitlines()
    # Remove the last complete pair and keep the remaining worker identity valid.
    journal.path.write_text(rows[0] + "\n" + rows[3] + "\n", encoding="utf-8")
    with pytest.raises(ValueError):
        candidate_dispatch(tmp_path, state, "task", 1, envelope, fingerprint)


def test_resume_blocks_unfinished_effect(tmp_path):
    state, envelope, journal, policy = setup_journal(tmp_path)
    (tmp_path / "state.json").write_text(json.dumps(state), encoding="utf-8")
    policy.begin("tool", tool="write_file")
    assert dispatch_resume_blocker(tmp_path)["blocker"] == "dispatch_requires_reconcile"


def test_merged_candidate_detects_removed_evidence(tmp_path, monkeypatch):
    from test_continuation import make_project
    from test_runner import contract, task, worker
    from vanguard.reconciliation import reconcile
    from vanguard.runner import Orchestrator

    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "1")
    repo = make_project(tmp_path)
    root = tmp_path / "run"
    result = Orchestrator(repo, contract([task("one")]), root, worker=worker, runtime={}).execute()
    assert result["tasks"]["one"]["status"] == "merged"
    assert reconcile(root)["decision"] == "safe_to_continue"
    manifest = root / "evaluation/one/1.json"
    original = manifest.read_text(encoding="utf-8")
    document = json.loads(original)
    for event in document["events"]:
        if event.get("kind") == "candidate":
            event["dispatch_sha256"] = "0" * 64
    manifest.write_text(json.dumps(document), encoding="utf-8")
    assert reconcile(root)["decision"] != "safe_to_continue"
    manifest.write_text(original, encoding="utf-8")
    path = root / "dispatch.jsonl"
    path.write_text("", encoding="utf-8")
    assert reconcile(root)["decision"] != "safe_to_continue"
