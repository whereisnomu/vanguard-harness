import json

from vanguard.cli import usage_report


def test_usage_report_includes_codex_cli_turn_usage_across_attempts(tmp_path):
    run = tmp_path / "run"
    evidence = run / "evidence"
    evidence.mkdir(parents=True)
    (run / "state.json").write_text(json.dumps({
        "status": "complete",
        "tasks": {"implementation": {"status": "merged", "worker": {
            "backend": "codex", "model": None, "seconds": 4.0
        }}},
    }), encoding="utf-8")

    for attempt, usage in ((1, {"input_tokens": 100, "cached_input_tokens": 40,
                                "output_tokens": 10, "reasoning_output_tokens": 3}),
                           (2, {"input_tokens": 50, "cached_input_tokens": 25,
                                "output_tokens": 4, "reasoning_output_tokens": 1})):
        event = {"type": "turn.completed", "usage": usage}
        (evidence / f"codex-implementation-{attempt}.json").write_text(
            json.dumps({"code": 0, "output": json.dumps(event) + "\n"}), encoding="utf-8")
    (evidence / "codex-implementation-3.json").write_text("[]", encoding="utf-8")

    report = usage_report(run)

    assert report["recorded_api_calls"] == 0
    assert report["tokens_reported_by_api"] == {
        "prompt_tokens": None, "completion_tokens": None, "total_tokens": None
    }
    assert report["codex_cli_usage"] == {
        "worker_runs": 2,
        "reported_model_turns": 2,
        "input_tokens": 150,
        "cached_input_tokens": 65,
        "output_tokens": 14,
        "reasoning_output_tokens": 4,
        "total_tokens": 164,
    }
    assert report["tasks"]["implementation"]["codex_cli_usage"] == {
        "reported_model_turns": 2,
        "input_tokens": 150,
        "cached_input_tokens": 65,
        "output_tokens": 14,
        "reasoning_output_tokens": 4,
        "total_tokens": 164,
    }


def test_usage_report_summarises_repairs_and_first_pass_outcomes(tmp_path):
    run = tmp_path / "run"
    evidence = run / "evidence"
    evidence.mkdir(parents=True)
    (run / "state.json").write_text(json.dumps({
        "status": "complete",
        "tasks": {
            "clean": {"status": "merged", "attempt": 1},
            "repaired": {"status": "merged", "attempt": 2},
            "failed": {"status": "failed", "attempt": 1},
            "pending": {"status": "pending", "attempt": 0},
        },
    }), encoding="utf-8")
    (evidence / "clean-1.json").write_text(json.dumps({"repairs": []}), encoding="utf-8")
    (evidence / "repaired-1.json").write_text(
        json.dumps({"repairs": [{"attempt": 1}]}), encoding="utf-8")
    (evidence / "repaired-2.json").write_text(json.dumps({"repairs": []}), encoding="utf-8")
    (evidence / "failed-1.json").write_text('{"broken"', encoding="utf-8")

    quality = usage_report(run)["quality"]

    assert quality["tasks"]["clean"] == {
        "status": "merged", "attempts": 1, "repairs": 0, "first_pass": True,
    }
    assert quality["tasks"]["repaired"] == {
        "status": "merged", "attempts": 2, "repairs": 1, "first_pass": False,
    }
    assert quality["tasks"]["failed"] == {
        "status": "failed", "attempts": 1, "repairs": None, "first_pass": None,
    }
    assert quality["tasks"]["pending"]["attempts"] == 0
    assert quality["tasks"]["pending"]["repairs"] is None
    assert quality["first_pass"] == {"passed": 1, "known": 2, "unknown": 2}
    assert quality["measured_tasks"] == 2
    assert quality["repaired_tasks"] == 1
    assert quality["repair_rate"] == 0.5
    assert quality["gate"] is None


def test_usage_report_summarises_gate_reasons_from_saved_plan(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "state.json").write_text(json.dumps({"status": "complete", "tasks": {}}),
                                    encoding="utf-8")
    (run / "plan.json").write_text(json.dumps({
        "version": 1, "name": "Gate", "spec": "Check the derived gate.",
        "tasks": [{"id": "one", "title": "one", "prompt": "one", "depends_on": [],
                   "paths": ["src/app.py"], "checks": [["{python}", "-c", "print(1)"]]}],
        "integration_checks": [],
        "risk_review": {"risk": "low", "human_gate_required": False},
    }), encoding="utf-8")

    gate = usage_report(run)["quality"]["gate"]

    assert gate["required"] is True
    assert gate["derived_required"] is True
    assert gate["declared_required"] is False
    assert "outside the read-only allowlist" in gate["reasons"][0]
