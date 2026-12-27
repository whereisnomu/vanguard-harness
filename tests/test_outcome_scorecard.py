from vanguard.scorecard import build_scorecard


def test_scorecard_counts_attempts_once_and_keeps_unknowns_nullable():
    state = {
        "started_at": 100.0,
        "tasks": {
            "one": {"status": "merged", "attempt": 2},
            "two": {"status": "failed", "attempt": 1},
        },
    }
    events = [
        {"phase": "worker", "seconds": 8.0},
        {"phase": "checks", "seconds": 5.0},
        {"phase": "fingerprint", "seconds": 1.0},
    ]
    scorecard = build_scorecard(state, {"one": events}, now=112.0)
    assert scorecard["accepted"] == 1
    assert scorecard["attempted"] == 3
    assert scorecard["retries"] == 1
    assert scorecard["wall_seconds"] == 12.0
    assert scorecard["phase_seconds"]["worker"] == 8.0
    assert scorecard["phase_seconds"]["checks"] == 5.0
    assert scorecard["phase_seconds"]["fingerprint"] == 1.0
    assert scorecard["usage"]["total_tokens"] is None
    assert scorecard["usage"]["cost_usd"] is None
    assert scorecard["human_correction_minutes"] is None
