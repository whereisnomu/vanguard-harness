"""Summarize observed runs without treating unknown values as zero."""

import math
import statistics


def ratio(count, denominator):
    return {"count": count, "denominator": denominator,
            "rate": count / denominator if denominator else None}


def number(value):
    return type(value) in (float, int) and math.isfinite(value) and value >= 0


def duration(values):
    return {"observed": len(values), "mean": statistics.mean(values) if values else None,
            "stdev": statistics.stdev(values) if len(values) > 1 else None}


def summarize(rows, expected, *, injected_defects=None):
    if type(expected) is not int or expected < len(rows) or expected < 0:
        raise ValueError("Invalid expected count")
    repeats = [row["repeat"] for row in rows]
    if len(set(repeats)) != len(repeats):
        raise ValueError("Duplicate repeat")
    successes = [r for r in rows if r.get("status") == "complete" and r.get("oracle_pass") is True]
    claimed = [r for r in rows if r.get("status") == "complete"]
    defects = [r for r in rows if r.get("defect_injected") is True]
    defect_count = len(defects) if injected_defects is None else injected_defects
    if type(defect_count) is not int or not len(defects) <= defect_count <= expected:
        raise ValueError("Invalid injected defect count")
    seconds = [r["seconds"] for r in rows if number(r.get("seconds"))]
    costs = [r["cost_usd"] for r in rows if number(r.get("cost_usd"))]
    return {"autonomous": ratio(len(successes), expected),
            "false_success": ratio(sum(r.get("oracle_pass") is False for r in claimed), len(claimed)),
            "unverified_success": sum(type(r.get("oracle_pass")) is not bool for r in claimed),
            "confirmed_repairs": ratio(sum(r.get("corrected") is True for r in defects), defect_count),
            "missing": expected - len(rows),
            "blocked": sum(r.get("status") in ("paused", "failed", "blocked", "unsupported") for r in rows),
            "seconds": duration(seconds),
            "successful_seconds": duration([r["seconds"] for r in successes if number(r.get("seconds"))]),
            "seconds_per_success": sum(seconds) / len(successes) if successes and len(seconds) == expected else None,
            "cost_per_success_usd": sum(costs) / len(successes) if successes and len(costs) == expected else None,
            "unknown_cost": expected - len(costs),
            "repeats": sorted(rows, key=lambda row: row["repeat"])}


def compare(baseline, candidate):
    """Report differences only when both arms have complete observations."""
    result = {}
    for metric in ("autonomous", "false_success", "confirmed_repairs"):
        a, b = baseline[metric]["rate"], candidate[metric]["rate"]
        result[metric] = None if a is None or b is None else b - a
    for metric in ("seconds_per_success", "cost_per_success_usd"):
        a, b = baseline[metric], candidate[metric]
        result[metric] = None if a is None or b is None else b - a
    return result
