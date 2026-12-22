import hashlib
import json

import pytest

from vanguard.dispatch_evidence import DispatchJournal, TaskDispatch
from vanguard.provenance import capture_environment, provenance_report


def test_provenance_records_only_safe_model_metadata(tmp_path):
    plan = {"tasks": []}
    state = {"run_id": "run", "plan_hash": hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest(),
             "environment": capture_environment(), "tasks": {"task": {"attempt": 1, "envelope_sha256": "abc"}}}
    (tmp_path / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    (tmp_path / "state.json").write_text(json.dumps(state), encoding="utf-8")
    (tmp_path / "runtime.json").write_text(json.dumps({"selected": {
        "backend": "local", "model": "configured", "seed": 42, "key_env": "SECRET", "base_url": "secret-url"
    }}), encoding="utf-8")
    journal = DispatchJournal(tmp_path, state)
    dispatch = TaskDispatch(journal, {"run_id": "run", "task_id": "task", "policy_version": 1,
                            "allowed_tools": [], "risk_tier": "low", "data_class": "public",
                            "budgets": {"max_cost": None}}, "abc", 1, False)
    step = dispatch.begin("model", billable=True)
    dispatch.finish(step, "returned", {"total_tokens": 1, "model_metadata": {
        "model": "reported", "system_fingerprint": "sk-abcdefghijklmnop", "requested_seed": 42}}, billable=True)
    report = provenance_report(tmp_path)
    assert report["configured"]["selected"]["seed"] == 42
    assert report["reported"][0]["model"] == "reported"
    assert "system_fingerprint" not in report["reported"][0]
    assert "secret-url" not in json.dumps(report)
    assert "SECRET" not in json.dumps(report)


def test_provenance_rejects_changed_plan(tmp_path):
    (tmp_path / "state.json").write_text(json.dumps({"plan_hash": "wrong"}), encoding="utf-8")
    (tmp_path / "plan.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="fingerprint"):
        provenance_report(tmp_path)
