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
