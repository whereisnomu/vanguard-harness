"""Known observations for the comparison report."""

import pytest

from metrics import summarize


def test_counts_keep_blocked_missing_and_unknown_cost_visible():
    rows = [
        {"repeat": 1, "status": "complete", "oracle_pass": True, "corrected": True,
         "repair_opportunity": True, "defect_injected": True, "seconds": 2, "cost_usd": 1},
        {"repeat": 2, "status": "complete", "oracle_pass": False, "corrected": False,
         "repair_opportunity": True, "defect_injected": True, "seconds": 4, "cost_usd": None},
        {"repeat": 3, "status": "paused", "oracle_pass": None, "corrected": False,
         "repair_opportunity": False, "defect_injected": True, "seconds": 6, "cost_usd": None},
    ]
    report = summarize(rows, expected=4)
    assert report["autonomous"] == {"count": 1, "denominator": 4, "rate": 0.25}
    assert report["false_success"] == {"count": 1, "denominator": 2, "rate": 0.5}
    assert report["confirmed_repairs"] == {"count": 1, "denominator": 3, "rate": 1 / 3}
    assert report["missing"] == 1 and report["blocked"] == 1
    assert report["seconds"]["mean"] == 4
    assert report["cost_per_success_usd"] is None
    assert report["seconds_per_success"] is None
    assert report["unknown_cost"] == 3
    assert len(report["repeats"]) == 3


def test_zero_denominators_and_incomplete_cost_are_unknown():
    empty = summarize([], expected=3)
    assert empty["autonomous"]["rate"] == 0
    assert empty["false_success"]["rate"] is None
    assert empty["confirmed_repairs"]["rate"] is None
    assert empty["cost_per_success_usd"] is None
    report = summarize([{"repeat": 1, "status": "complete", "oracle_pass": True,
                         "seconds": None, "cost_usd": None}], expected=1)
    assert report["cost_per_success_usd"] is None
    assert report["seconds"]["mean"] is None


def test_repeated_observations_cannot_inflate_denominators():
    with pytest.raises(ValueError):
        summarize([{"repeat": 1}, {"repeat": 1}], expected=3)


def test_cost_includes_failed_attempts_when_all_billing_is_known():
    report = summarize([{"repeat": 1, "status": "complete", "oracle_pass": True,
                         "seconds": 2, "cost_usd": 1},
                        {"repeat": 2, "status": "paused", "oracle_pass": None,
                         "seconds": 8, "cost_usd": 2}], expected=2)
    assert report["cost_per_success_usd"] == 3
    assert report["successful_seconds"]["mean"] == 2
    assert report["seconds_per_success"] == 10


def test_missing_duration_cannot_improve_time_per_success():
    report = summarize([{"repeat": 1, "status": "complete", "oracle_pass": True, "seconds": 2}],
                       expected=2)
    assert report["seconds_per_success"] is None


def test_unverified_claims_and_missing_injected_defects_remain_visible():
    report = summarize([{"repeat": 1, "status": "complete", "oracle_pass": None,
                         "defect_injected": True}], expected=3, injected_defects=3)
    assert report["false_success"]["denominator"] == 1
    assert report["unverified_success"] == 1
    assert report["confirmed_repairs"]["denominator"] == 3
