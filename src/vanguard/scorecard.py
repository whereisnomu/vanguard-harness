"""Outcome and timing summary derived from persisted controller observations."""

import time
import math


def build_profile_comparison(rows, *, baseline_profile, candidate_profile,
                             baseline_workers=1, candidate_workers=2):
    """Summarize measured, fingerprint-matched scenario outcomes for two selections."""
    if not baseline_profile or not candidate_profile or baseline_profile == candidate_profile:
        raise ValueError("select two distinct profile routes explicitly")
    if type(baseline_workers) is not int or baseline_workers not in (1, 2) \
            or type(candidate_workers) is not int or candidate_workers not in (1, 2):
        raise ValueError("workers must be explicitly selected as 1 or 2")
    grouped = {baseline_profile: {}, candidate_profile: {}}
    for row in rows:
        if not isinstance(row, dict) or row.get("label") not in (
                "live_model", "live_browser", "live_native_ui"):
            continue
        profile = row.get("profile")
        if profile not in grouped or row.get("workers") != (
                baseline_workers if profile == baseline_profile else candidate_workers):
            continue
        key = (row.get("case"), row.get("fixture_hash"), row.get("oracle_hash"),
               row.get("catalogue_hash"), row.get("environment_hash"))
        if not all(key) or not isinstance(key[0], str):
            continue
        grouped[profile].setdefault(key, []).append(row)
    matched = set(grouped[baseline_profile]) & set(grouped[candidate_profile])
    # Keep only identities with one unambiguous observation for each selected route.
    matched = {key for key in matched if len(grouped[baseline_profile][key]) == 1
               and len(grouped[candidate_profile][key]) == 1}
    if not matched:
        raise ValueError("no unambiguous scenarios match across fixture, oracle, catalogue and environment")
    class_by_prefix = {"CODE-": "software", "UI-": "ui", "APP-": "application"}

    def summarize(profile, workers):
        selected = [grouped[profile][key][0] for key in sorted(matched)]
        classes = {}
        for row in selected:
            kind = next((name for prefix, name in class_by_prefix.items()
                         if row["case"].startswith(prefix)), "unknown")
            bucket = classes.setdefault(kind, {"accepted": 0, "attempted": 0, "retries": 0,
                                                "denominator": 0})
            bucket["denominator"] += 1
            bucket["accepted"] += row.get("status") == "accepted"
            bucket["attempted"] += row.get("attempts", 1) if type(row.get("attempts", 1)) is int else 0
            bucket["retries"] += row.get("retries", 0) if type(row.get("retries", 0)) is int else 0
        latencies = sorted(row["latency_seconds"] for row in selected
                           if type(row.get("latency_seconds")) in (int, float)
                           and math.isfinite(row["latency_seconds"]) and row["latency_seconds"] >= 0)
        p95 = latencies[max(0, math.ceil(.95 * len(latencies)) - 1)] if latencies else None
        usages = [row.get("usage", {}) for row in selected]
        usage = {}
        for field in ("prompt_tokens", "completion_tokens", "total_tokens", "cost_usd"):
            values = [item.get(field) for item in usages]
            usage[field] = sum(values) if values and all(type(value) in (int, float) and
                                                        math.isfinite(value) for value in values) else None
        coverage = [item.get("coverage", "unknown") for item in usages]
        usage["coverage"] = ("complete" if coverage and all(value == "complete" for value in coverage)
                             else "partial" if any(value in ("complete", "partial") for value in coverage)
                             else "unknown")
        corrections = [row.get("human_correction_minutes") for row in selected]
        human_minutes = (sum(corrections) if corrections and all(type(value) in (int, float)
                         and math.isfinite(value) and value >= 0 for value in corrections) else None)
        return {"workers": workers, "scenarios": len(selected), "classes": classes,
                "latency_p95_seconds": {"value": p95, "exploratory": True},
                "usage": usage, "human_correction_minutes": human_minutes}

    return {"matched_scenarios": len(matched), "profiles": {
        baseline_profile: summarize(baseline_profile, baseline_workers),
        candidate_profile: summarize(candidate_profile, candidate_workers)},
        "policy_changed": False}


def build_scorecard(state, events_by_task, *, now=None, usage=None):
    tasks = state.get("tasks", {})
    attempts = sum(max(0, int(record.get("attempt", 0))) for record in tasks.values())
    phases = {}
    for event_lists in events_by_task.values():
        for events in event_lists if event_lists and isinstance(event_lists[0], list) else [event_lists]:
            for event in events:
                phase, seconds = event.get("phase"), event.get("seconds")
                if (isinstance(phase, str) and type(seconds) in (int, float)
                        and seconds >= 0):
                    phases[phase] = round(phases.get(phase, 0.0) + seconds, 3)
    usage = usage or {}
    started = state.get("started_at")
    wall = round(max(0.0, (time.time() if now is None else now) - started), 3) if type(started) in (int, float) else None
    return {
        "accepted": sum(record.get("status") == "merged" for record in tasks.values()),
        "attempted": attempts,
        "retries": max(0, attempts - len(tasks)),
        "wall_seconds": wall,
        "phase_seconds": phases,
        "usage": {
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "total_tokens": usage.get("total_tokens"),
            "cost_usd": usage.get("cost_usd"),
            "coverage": usage.get("coverage", "unknown"),
        },
        "human_correction_minutes": state.get("human_correction_minutes"),
    }
