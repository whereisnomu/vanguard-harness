import json

import pytest

from vanguard.control_plane import (
    ControlPlaneError,
    ControlPlaneLog,
    make_operation,
    make_policy_decision,
    make_run_envelope,
    payload_digest,
    redact_payload,
    validate_operation,
    validate_run_envelope,
)


NOW = "2026-11-29T00:00:00+00:00"


def envelope():
    return make_run_envelope(
        run_id="run-1", task_id="run", goal_ref="goal:run-1",
        spec_hash="a" * 64, risk_class="low", data_class="internal",
        allowed_tools=["controller.git", "worker"], allowed_paths=["src/", "tests/"],
        provider="local", model="fixture", model_version="1", time_seconds=120,
        retry_limit=None, cost_limit_microunits=None, cost_status="unknown",
        rollback_target="a" * 40, created_at=NOW,
    )


def decision(operation_id="op-1", decision_id="decision-1"):
    return make_policy_decision(
        decision_id=decision_id, run_id="run-1", task_id="task-1", operation_id=operation_id,
        policy_version="vanguard-control-plane/v1", decision="allow", tool="worker",
        resource="src/example.py", action="write", reason_code="scope_allowed", at=NOW,
    )


def operation(operation_id="op-1", idempotency_key="idem-1", status="completed"):
    return make_operation(
        run_id="run-1", task_id="task-1", operation_id=operation_id,
        idempotency_key=idempotency_key, policy_decision_id="decision-1", tool="worker",
        resource="src/example.py", action="write", status=status, evidence_refs=["evidence/task.json"],
        latency_ms=12,
        usage={"status": "known", "input_tokens": 2, "cached_input_tokens": 0,
               "output_tokens": 3, "cost_microunits": 7, "raw_ref": "evidence/usage.json"},
        payload_digest=payload_digest({"path": "src/example.py", "prompt": "do not persist this"}), at=NOW,
    )


def test_run_envelope_is_versioned_and_fail_closed():
    value = envelope()
    assert validate_run_envelope(value)["spec_hash"] == "a" * 64

    unsafe = dict(value)
    unsafe["allowed_paths"] = ["C:/secrets"]
    with pytest.raises(ControlPlaneError):
        validate_run_envelope(unsafe)

    oversized = dict(value)
    oversized["model"] = "x" * 257
    with pytest.raises(ControlPlaneError):
        validate_run_envelope(oversized)

    secret_field = dict(value)
    secret_field["api_key"] = "must not be recorded"
    with pytest.raises(ControlPlaneError, match="secret"):
        validate_run_envelope(secret_field)

    invalid_time = dict(value)
    invalid_time["created_at"] = "not-a-time+00:00"
    with pytest.raises(ControlPlaneError, match="ISO-8601"):
        validate_run_envelope(invalid_time)


def test_unknown_usage_is_not_silently_zero():
    record = operation(status="unknown")
    record["usage"] = {"status": "unknown", "input_tokens": None,
                       "cached_input_tokens": None, "output_tokens": None,
                       "cost_microunits": 0, "raw_ref": None}
    with pytest.raises(ControlPlaneError, match="unknown usage"):
        validate_operation(record)


def test_payload_digest_redacts_content_before_hashing():
    safe = redact_payload({"path": "src/a.py", "prompt": "private prompt", "nested": {
        "authorization": "Bearer secret", "line": 4}})
    assert safe["prompt"] == "[REDACTED]"
    assert safe["nested"]["authorization"] == "[REDACTED]"
    assert "private prompt" not in json.dumps(safe)
    assert len(payload_digest(safe)) == 64


def test_control_plane_log_requires_decision_and_detects_replay(tmp_path):
    log = ControlPlaneLog(tmp_path / "control-plane.jsonl")
    log.append_envelope(envelope())
    with pytest.raises(ControlPlaneError, match="policy decision"):
        log.append_operation(operation())

    log.append_policy_decision(decision())
    first = log.append_operation(operation())
    replay = log.append_operation(operation())
    assert first["status"] == "appended"
    assert replay["status"] == "replay"
    assert len(log.records()) == 3

    conflicting = operation(status="failed")
    with pytest.raises(ControlPlaneError, match="duplicate operation"):
        log.append_operation(conflicting)


def test_denied_operation_cannot_be_recorded_as_completed(tmp_path):
    log = ControlPlaneLog(tmp_path / "control-plane.jsonl")
    log.append_envelope(envelope())
    denied = decision(decision_id="decision-2")
    denied["decision"] = "deny"
    log.append_policy_decision(denied)
    record = operation(operation_id="op-1", status="completed")
    record["policy_decision_id"] = "decision-2"
    with pytest.raises(ControlPlaneError, match="cannot be completed"):
        log.append_operation(record)


def test_operation_must_match_decision_tool_resource_and_action(tmp_path):
    log = ControlPlaneLog(tmp_path / "control-plane.jsonl")
    log.append_envelope(envelope())
    log.append_policy_decision(decision())
    record = operation()
    record["resource"] = "tests/example.py"
    with pytest.raises(ControlPlaneError, match="correlation"):
        log.append_operation(record)


def test_log_order_is_envelope_then_decision_then_operation(tmp_path):
    path = tmp_path / "control-plane.jsonl"
    log = ControlPlaneLog(path)
    log.append_envelope(envelope())
    log.append_policy_decision(decision())
    log.append_operation(operation())
    records = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join([records[1], records[0], records[2]]) + "\n", encoding="utf-8")
    with pytest.raises(ControlPlaneError, match="first|before"):
        log.records()


def test_log_is_append_only_and_corruption_fails_closed(tmp_path):
    path = tmp_path / "control-plane.jsonl"
    log = ControlPlaneLog(path)
    log.append_envelope(envelope())
    before = path.read_text(encoding="utf-8")
    log.append_policy_decision(decision())
    assert path.read_text(encoding="utf-8").startswith(before)

    path.write_text(path.read_text(encoding="utf-8") + "not-json\n", encoding="utf-8")
    with pytest.raises(ControlPlaneError, match="not JSON"):
        log.records()
