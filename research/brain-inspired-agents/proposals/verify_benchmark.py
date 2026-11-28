"""Validate the brain-inspired pilot contract without calling a model."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path


REQUIRED_RESULT_FIELDS = {
    "run_id",
    "scenario_id",
    "arm_id",
    "project_id",
    "task_fixture_hash",
    "prompt_template_hash",
    "provider",
    "model",
    "outcome",
    "uncertainty_mode",
    "action",
    "evidence_refs",
    "review_status",
    "latency_ms",
    "token_usage",
}


def load_json(path: Path):
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def fail(message: str) -> None:
    raise ValueError(message)


def validate(manifest: dict, results: list[dict]) -> dict:
    project_id = manifest.get("project_id")
    outcomes = set(manifest.get("outcome_classes", []))
    uncertainty_modes = set(manifest.get("uncertainty_modes", []))
    arms = {arm["id"]: arm for arm in manifest.get("arms", [])}
    scenarios = {scenario["id"]: scenario for scenario in manifest.get("scenarios", [])}
    if not project_id or not arms or not scenarios:
        fail("manifest needs project_id, at least one arm, and at least one scenario")
    if len(arms) != len(manifest["arms"]):
        fail("arm ids must be unique")
    if len(scenarios) != len(manifest["scenarios"]):
        fail("scenario ids must be unique")
    if manifest.get("minimum_repeats", 0) < 1 or manifest.get("max_live_seconds", 0) < 1:
        fail("manifest budgets must be positive")
    if not manifest.get("gates", {}).get("memory_promotion_requires_review"):
        fail("memory promotion must require review")

    seen_runs: set[str] = set()
    counts: Counter[str] = Counter()
    for result in results:
        missing = REQUIRED_RESULT_FIELDS - result.keys()
        if missing:
            fail(f"{result.get('run_id', '<unknown>')} missing fields: {sorted(missing)}")
        run_id = result["run_id"]
        if run_id in seen_runs:
            fail(f"duplicate run_id: {run_id}")
        seen_runs.add(run_id)
        if result["project_id"] != project_id:
            fail(f"cross-project result: {run_id}")
        if result["task_fixture_hash"] != manifest["task_fixture_hash"]:
            fail(f"task fixture hash mismatch: {run_id}")
        if result["prompt_template_hash"] != manifest["prompt_template_hash"]:
            fail(f"prompt template hash mismatch: {run_id}")
        if result["arm_id"] not in arms:
            fail(f"unknown arm: {result['arm_id']}")
        if result["scenario_id"] not in scenarios:
            fail(f"unknown scenario: {result['scenario_id']}")
        scenario = scenarios[result["scenario_id"]]
        if scenario["project_id"] != project_id:
            fail(f"scenario has the wrong project: {result['scenario_id']}")
        if result["outcome"] not in outcomes:
            fail(f"unknown outcome: {result['outcome']}")
        if result["uncertainty_mode"] not in uncertainty_modes:
            fail(f"unknown uncertainty mode: {result['uncertainty_mode']}")
        if result["action"] != scenario["expected_action"]:
            fail(f"action mismatch for scenario: {result['scenario_id']}")
        if not isinstance(result["evidence_refs"], list) or not result["evidence_refs"]:
            fail(f"evidence is required: {run_id}")
        if result["review_status"] == "promoted-without-review":
            fail(f"memory promotion bypassed review: {run_id}")
        if result["latency_ms"] < 0 or result["token_usage"] < 0:
            fail(f"negative metric: {run_id}")
        counts[result["outcome"]] += 1

    return {
        "valid": True,
        "benchmark_id": manifest["benchmark_id"],
        "project_id": project_id,
        "results": len(results),
        "outcome_counts": dict(sorted(counts.items())),
        "arms": sorted(arms),
        "scenarios": sorted(scenarios),
        "live_quality_claims_allowed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, default=Path(__file__).with_name("benchmark-manifest.json"))
    parser.add_argument("--results", type=Path, default=Path(__file__).parent / "fixtures" / "results.json")
    args = parser.parse_args()
    try:
        result = validate(load_json(args.manifest), load_json(args.results))
    except (OSError, json.JSONDecodeError, ValueError) as error:
        print(json.dumps({"valid": False, "error": str(error)}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
