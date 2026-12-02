import vanguard.scorecard as scorecard


def test_profile_comparison_reports_only_matched_measured_rows():
    rows = [
        {"case": "CODE-01", "variant": "baseline", "status": "accepted", "label": "live_model",
         "profile": "route-a", "workers": 1, "fixture_hash": "f", "oracle_hash": "o",
         "catalogue_hash": "c", "environment_hash": "e", "attempts": 2, "retries": 1,
         "latency_seconds": 4, "human_correction_minutes": None,
         "usage": {"total_tokens": None, "cost_usd": None, "coverage": "unknown"}},
        {"case": "CODE-01", "variant": "candidate", "status": "rejected", "label": "live_model",
         "profile": "route-b", "workers": 2, "fixture_hash": "f", "oracle_hash": "o",
         "catalogue_hash": "c", "environment_hash": "e", "attempts": 1, "retries": 0,
         "latency_seconds": 8, "human_correction_minutes": 3,
         "usage": {"total_tokens": 9, "cost_usd": None, "coverage": "partial"}},
        {"case": "UI-01", "variant": "candidate", "status": "accepted", "label": "live_model",
         "profile": "route-b", "workers": 2, "fixture_hash": "different", "oracle_hash": "o",
         "catalogue_hash": "c", "environment_hash": "e", "attempts": 1, "retries": 0,
         "latency_seconds": 2},
    ]
    assert hasattr(scorecard, "build_profile_comparison"), "comparison report API is missing"
    report = scorecard.build_profile_comparison(rows, baseline_profile="route-a",
                                                candidate_profile="route-b")
    assert report["matched_scenarios"] == 1
    assert report["profiles"]["route-a"]["workers"] == 1
    assert report["profiles"]["route-b"]["workers"] == 2
    assert report["profiles"]["route-a"]["classes"]["software"]["accepted"] == 1
    assert report["profiles"]["route-b"]["classes"]["software"]["attempted"] == 1
    assert report["profiles"]["route-b"]["latency_p95_seconds"]["exploratory"] is True
    assert report["profiles"]["route-b"]["usage"]["total_tokens"] == 9
    assert report["profiles"]["route-b"]["usage"]["cost_usd"] is None
    assert report["profiles"]["route-b"]["human_correction_minutes"] == 3


def test_profile_comparison_rejects_ambiguous_worker_selection():
    assert hasattr(scorecard, "build_profile_comparison"), "comparison report API is missing"
    try:
        scorecard.build_profile_comparison([], baseline_profile="route-a", candidate_profile="route-b",
                                           baseline_workers=0)
    except ValueError:
        return
    raise AssertionError("worker count must be explicitly 1 or 2")
