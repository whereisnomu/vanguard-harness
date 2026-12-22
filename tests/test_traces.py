import json

from vanguard.dispatch_evidence import DispatchJournal, TaskDispatch
from vanguard.traces import trace_report
from vanguard.step_review import add_review, export_reviews, inspect_reviews, list_reviews


def test_trace_exports_timed_spans_and_cost_without_payloads(tmp_path):
    state = {"run_id": "run-1", "tasks": {"task": {"attempt": 1, "envelope_sha256": "abc"}}}
    (tmp_path / "state.json").write_text(json.dumps(state), encoding="utf-8")
    journal = DispatchJournal(tmp_path, state)
    dispatch = TaskDispatch(journal, {"run_id": "run-1", "task_id": "task", "policy_version": 1,
                            "allowed_tools": ["read_file"], "risk_tier": "low", "data_class": "public",
                            "budgets": {"max_cost": None}}, "abc", 1, False)
    correlation = dispatch.begin("model", billable=True)
    dispatch.finish(correlation, "returned", {"total_tokens": 10, "cost_usd": 0.02}, billable=True)
    report = trace_report(tmp_path)
    assert report["steps"][0]["known_usd"] == 0.02
    assert report["steps"][0]["total_tokens"] == 10
    spans = report["otlp"]["resourceSpans"][0]["scopeSpans"][0]["spans"]
    assert spans[0]["name"] == "model"
    assert int(spans[0]["endTimeUnixNano"]) >= int(spans[0]["startTimeUnixNano"])
    assert len(spans[0]["traceId"]) == 32 and len(spans[0]["spanId"]) == 16


def test_legacy_journal_does_not_invent_timestamps(tmp_path):
    state = {"run_id": "run-1", "tasks": {"task": {"attempt": 1, "envelope_sha256": "abc"}}}
    (tmp_path / "state.json").write_text(json.dumps(state), encoding="utf-8")
    journal = DispatchJournal(tmp_path, state)
    dispatch = TaskDispatch(journal, {"run_id": "run-1", "task_id": "task", "policy_version": 1,
                            "allowed_tools": [], "risk_tier": "low", "data_class": "public",
                            "budgets": {"max_cost": None}}, "abc", 1, False)
    dispatch.begin("model")
    rows = [json.loads(line) for line in (tmp_path / "dispatch.jsonl").read_text().splitlines()]
    for row in rows:
        row.pop("time_unix_nano", None)
    (tmp_path / "dispatch.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    report = trace_report(tmp_path)
    assert report["untimed_steps"] == 1
    assert not report["otlp"]["resourceSpans"][0]["scopeSpans"][0]["spans"]


def test_review_is_bound_to_a_real_step_and_redacts_credentials(tmp_path):
    state = {"run_id": "run-1", "tasks": {"task": {"attempt": 1, "envelope_sha256": "abc"}}}
    (tmp_path / "state.json").write_text(json.dumps(state), encoding="utf-8")
    journal = DispatchJournal(tmp_path, state)
    dispatch = TaskDispatch(journal, {"run_id": "run-1", "task_id": "task", "policy_version": 1,
                            "allowed_tools": [], "risk_tier": "low", "data_class": "public",
                            "budgets": {"max_cost": None}}, "abc", 1, False)
    step = dispatch.begin("model")
    dispatch.finish(step, "returned")
    record = add_review(tmp_path, step, "Check token sk-abcdefghijklmnop", "reviewer")
    assert "sk-abcdef" not in record["comment"]
    assert list_reviews(tmp_path)[0]["current"] is True
    snapshot = tmp_path / "review.json"
    export_reviews(tmp_path, snapshot)
    exported = inspect_reviews(snapshot)
    assert exported["read_only"] and exported["reviews"][0]["step"] == step
    assert "sk-abcdef" not in snapshot.read_text(encoding="utf-8")
    import pytest
    with pytest.raises(ValueError, match="step"):
        add_review(tmp_path, "unknown", "comment", "reviewer")
