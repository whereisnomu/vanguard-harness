"""Outcome and timing summary derived from persisted controller observations."""

import math
import json
import time

from .scenario_catalog import scenario_class


def build_profile_comparison(rows, *, baseline_profile, candidate_profile,
                             baseline_workers=1, candidate_workers=2, expected_cases=(),
                             expected_labels=None, expected_inputs=None, repeats=(1, 2, 3)):
    """Compare complete baseline/candidate pairs using frozen input fingerprints."""
    if not isinstance(baseline_profile, str) or not baseline_profile.strip() \
            or not isinstance(candidate_profile, str) or not candidate_profile.strip():
        raise ValueError("select both profile routes explicitly")
    if type(baseline_workers) is not int or baseline_workers not in (1, 2) \
            or type(candidate_workers) is not int or candidate_workers not in (1, 2):
        raise ValueError("workers must be explicitly selected as 1 or 2")
    expected_cases = tuple(expected_cases)
    repeats = tuple(repeats)
    if (not expected_cases or len(set(expected_cases)) != len(expected_cases)
            or any(scenario_class(case) is None for case in expected_cases)):
        raise ValueError("comparison requires the unique frozen scenario case ids")
    if (not repeats or len(set(repeats)) != len(repeats)
            or any(type(repeat) is not int or repeat < 1 for repeat in repeats)):
        raise ValueError("comparison repeats must be unique positive integers")
    expected_labels = expected_labels or {}
    expected_inputs = expected_inputs or {}
    variants = {
        "baseline": {"profile": baseline_profile, "workers": baseline_workers, "rows": {}},
        "candidate": {"profile": candidate_profile, "workers": candidate_workers, "rows": {}},
    }
    duplicates = {name: [] for name in variants}
    invalid_rows = []
    extras = []
    for row in rows:
        if not isinstance(row, dict) or row.get("label") not in (
                "live_model", "live_browser", "live_native_ui"):
            continue
        variant = row.get("variant")
        if variant not in variants:
            continue
        selection = variants[variant]
        if (row.get("profile") != selection["profile"]
                or row.get("workers") != selection["workers"]):
            continue
        case, repeat = row.get("case"), row.get("repeat")
        if case not in expected_cases:
            extras.append({"variant": variant, "case": case, "repeat": repeat})
            continue
        key = (case, repeat)
        required = ("fixture_hash", "oracle_hash", "catalogue_hash", "environment_hash",
                    "adapter_hash", "harness_hash", "profile", "model")
        versions = row.get("versions")
        status = row.get("status")
        attempts, retries = row.get("attempts"), row.get("retries")
        latency = row.get("latency_seconds")
        invalid_reasons = []
        if type(repeat) is not int or repeat not in repeats:
            invalid_reasons.append("repeat")
        if any(not isinstance(row.get(field), str) or not row[field] for field in required):
            invalid_reasons.append("identity")
        if not isinstance(versions, dict) or not versions:
            invalid_reasons.append("versions")
        usage = row.get("usage")
        if not isinstance(usage, dict):
            invalid_reasons.append("usage")
        else:
            usage_coverage = usage.get("coverage", "unknown")
            if usage_coverage not in ("complete", "partial", "unknown"):
                invalid_reasons.append("usage_coverage")
            for field in ("prompt_tokens", "completion_tokens", "total_tokens"):
                value = usage.get(field)
                if value is not None and (type(value) is not int or value < 0):
                    invalid_reasons.append(f"usage_{field}")
            cost = usage.get("cost_usd")
            if cost is not None and (type(cost) not in (int, float)
                                     or not math.isfinite(cost) or cost < 0):
                invalid_reasons.append("usage_cost_usd")
            if (usage_coverage == "complete"
                    and any(usage.get(field) is None
                            for field in ("prompt_tokens", "completion_tokens", "total_tokens"))):
                invalid_reasons.append("usage_complete_missing_tokens")
        if status not in ("accepted", "rejected", "failed"):
            invalid_reasons.append("status")
        if type(row.get("accepted")) is not bool or row.get("accepted") != (status == "accepted"):
            invalid_reasons.append("accepted_status")
        if type(attempts) is not int or attempts < 1:
            invalid_reasons.append("attempts")
        if type(retries) is not int or retries < 0 or (type(attempts) is int and retries >= attempts):
            invalid_reasons.append("retries")
        if (type(latency) not in (int, float) or not math.isfinite(latency)
                or latency < 0):
            invalid_reasons.append("latency_seconds")
        correction = row.get("human_correction_minutes")
        if (correction is not None and (type(correction) not in (int, float)
                                        or not math.isfinite(correction) or correction < 0)):
            invalid_reasons.append("human_correction_minutes")
        if invalid_reasons:
            invalid_rows.append({"variant": variant, "case": case, "repeat": repeat,
                                 "reasons": sorted(set(invalid_reasons))})
            continue
        if key in selection["rows"]:
            duplicates[variant].append({"case": case, "repeat": repeat})
            continue
        selection["rows"][key] = row

    expected_keys = {(case, repeat) for case in expected_cases for repeat in repeats}
    coverage = {"expected_rows_per_variant": len(expected_keys)}
    for variant, selection in variants.items():
        actual = set(selection["rows"])
        coverage[f"{variant}_observed"] = len(actual)
        coverage[f"{variant}_missing"] = [
            {"case": case, "repeat": repeat} for case, repeat in sorted(expected_keys - actual)
        ]
        coverage[f"{variant}_duplicates"] = duplicates[variant]
    coverage["extras"] = extras
    coverage["invalid_rows"] = invalid_rows

    mismatched_inputs = []
    environment_hashes = set()
    matched = []
    for key in sorted(expected_keys):
        left = variants["baseline"]["rows"].get(key)
        right = variants["candidate"]["rows"].get(key)
        if left is None or right is None:
            continue
        case, repeat = key
        kind = scenario_class(case)
        expected = {"catalogue_hash": expected_inputs.get("catalogue_hash"),
                    "fixture_hash": expected_inputs.get("fixture_hashes", {}).get(kind),
                    "oracle_hash": expected_inputs.get("oracle_hashes", {}).get(kind)}
        reasons = []
        if left.get("label") != right.get("label"):
            reasons.append("label")
        expected_label = expected_labels.get(case)
        if expected_label and (left.get("label") != expected_label or right.get("label") != expected_label):
            reasons.append("expected_label")
        for field in ("fixture_hash", "oracle_hash", "catalogue_hash", "environment_hash"):
            if left.get(field) != right.get(field):
                reasons.append(field)
        if left.get("adapter_hash") != right.get("adapter_hash"):
            reasons.append("adapter_hash")
        if (json.dumps(left.get("versions"), sort_keys=True, separators=(",", ":"))
                != json.dumps(right.get("versions"), sort_keys=True, separators=(",", ":"))):
            reasons.append("versions")
        for field in ("fixture_hash", "oracle_hash", "catalogue_hash"):
            if expected.get(field) is not None and left.get(field) != expected[field]:
                reasons.append(f"frozen_{field}")
        if reasons:
            mismatched_inputs.append({"case": case, "repeat": repeat, "fields": sorted(set(reasons))})
            continue
        environment_hashes.add(left["environment_hash"])
        matched.append(key)
    coverage["mismatched_inputs"] = mismatched_inputs
    coverage["environment_fingerprints"] = sorted(environment_hashes)
    if len(environment_hashes) > 1:
        coverage["environment_changed"] = True
    else:
        coverage["environment_changed"] = False
    if coverage["environment_changed"]:
        matched = []

    def summarize(variant):
        selection = variants[variant]
        selected = [selection["rows"][key] for key in matched]
        classes = {}
        for row in selected:
            kind = scenario_class(row["case"])
            bucket = classes.setdefault(kind, {"accepted": 0, "attempted": 0, "retries": 0,
                                                "denominator": 0})
            bucket["denominator"] += 1
            bucket["accepted"] += row.get("status") == "accepted"
            bucket["attempted"] += row["attempts"]
            bucket["retries"] += row["retries"]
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
        rows_by_variant = selection["rows"]
        harness_hashes = sorted({row["harness_hash"] for row in rows_by_variant.values()})
        adapter_hashes = sorted({row["adapter_hash"] for row in rows_by_variant.values()})
        models = sorted({row["model"] for row in rows_by_variant.values()})
        versions = sorted({json.dumps(row["versions"], sort_keys=True, separators=(",", ":"))
                           for row in rows_by_variant.values()})
        return {"profile": selection["profile"], "workers": selection["workers"],
                "harness_hashes": harness_hashes, "adapter_hashes": adapter_hashes,
                "models": models, "versions": [json.loads(value) for value in versions],
                "scenarios": len({row["case"] for row in selected}), "observations": len(selected),
                "classes": classes,
                "latency_p95_seconds": {"value": p95, "exploratory": True},
                "usage": usage, "human_correction_minutes": human_minutes}

    complete = (set(matched) == expected_keys
                and all(not values for values in duplicates.values())
                and not extras and not invalid_rows and not mismatched_inputs
                and all(len({row["harness_hash"] for row in selection["rows"].values()}) == 1
                        and len({row["adapter_hash"] for row in selection["rows"].values()}) == 1
                        and len({row["model"] for row in selection["rows"].values()}) == 1
                        and len({json.dumps(row["versions"], sort_keys=True, separators=(",", ":"))
                                 for row in selection["rows"].values()}) == 1
                        for selection in variants.values()))
    coverage["status"] = "complete" if complete else "incomplete"
    return {"status": coverage["status"], "matched_scenarios": len({case for case, _ in matched}),
            "matched_observations": len(matched), "coverage": coverage,
            "variants": {variant: summarize(variant) for variant in variants},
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
