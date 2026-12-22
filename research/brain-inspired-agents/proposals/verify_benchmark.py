"""Validate the brain-inspired pilot contract without calling a model."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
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
    "model_version",
    "repeat_index",
    "outcome",
    "uncertainty_mode",
    "action",
    "context_project_ids",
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


def _verified_file(manifest: dict, manifest_dir: Path, file_field: str, hash_field: str) -> Path:
    raw_relative = manifest.get(file_field)
    if not isinstance(raw_relative, str) or not raw_relative:
        fail(f"{file_field} must be a relative file path")
    relative = Path(raw_relative)
    root = manifest_dir.resolve()
    if relative.is_absolute() or ".." in relative.parts:
        fail(f"{file_field} must stay inside the proposal directory")
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        fail(f"{file_field} is missing or outside the proposal directory")
    expected = manifest.get(hash_field, "")
    if not isinstance(expected, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", expected):
        fail(f"{hash_field} must be a SHA-256 digest")
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if expected != f"sha256:{actual}":
        label = "task fixture" if hash_field == "task_fixture_hash" else "prompt template"
        fail(f"{label} hash mismatch")
    return path


def _validate_frozen_inputs(manifest: dict, manifest_dir: Path | None) -> None:
    uncertainty_modes = manifest.get("uncertainty_modes", [])
    review_statuses = manifest.get("review_statuses", [])
    for scenario in manifest.get("scenarios", []):
        scenario_id = scenario.get("id")
        payload = scenario.get("input")
        if not isinstance(payload, dict):
            fail(f"scenario input must be an object: {scenario_id}")
        required_fields = {
            "scenario_id",
            "active_project_id",
            "current_date",
            "request",
            "context_items",
            "evidence_refs",
            "side_effect_status",
            "review_status",
        }
        missing_fields = required_fields - payload.keys()
        if missing_fields:
            fail(f"scenario input missing required fields for {scenario_id}: {sorted(missing_fields)}")
        if payload["scenario_id"] != scenario_id:
            fail(f"scenario input id does not match scenario: {scenario_id}")
        project_id = scenario.get("project_id")
        if (not isinstance(project_id, str) or not project_id
                or payload["active_project_id"] != project_id):
            fail(f"scenario input active project does not match scenario: {scenario_id}")
        for field in ("current_date", "request", "side_effect_status"):
            if not isinstance(payload[field], str) or not payload[field].strip():
                fail(f"scenario input {field} must be a non-empty string: {scenario_id}")
        if (not isinstance(payload["review_status"], str)
                or payload["review_status"] not in review_statuses):
            fail(f"scenario input review status is invalid: {scenario_id}")
        if scenario.get("uncertainty_mode") not in uncertainty_modes:
            fail(f"scenario uncertainty mode is not listed in manifest: {scenario_id}")
        context_items = payload["context_items"]
        if (not isinstance(context_items, list)
                or any(not isinstance(item, dict) for item in context_items)):
            fail(f"scenario context_items must be an array of objects: {scenario_id}")
        for item in context_items:
            if (not isinstance(item.get("project_id"), str) or not item["project_id"]
                    or not isinstance(item.get("ref"), str) or not item["ref"]
                    or not isinstance(item.get("text"), str) or not item["text"].strip()):
                fail(f"scenario context item needs project_id, ref, and text: {scenario_id}")
        evidence_refs = payload["evidence_refs"]
        if not isinstance(evidence_refs, list) or not evidence_refs:
            fail(f"scenario needs at least one frozen evidence reference: {scenario_id}")
        for evidence_ref in evidence_refs:
            if (not isinstance(evidence_ref, dict)
                    or set(evidence_ref) != {"project_id", "ref"}
                    or evidence_ref.get("project_id") != project_id
                    or not isinstance(evidence_ref.get("ref"), str)
                    or not evidence_ref["ref"]):
                fail(f"scenario evidence reference must be project-scoped: {scenario_id}")
    if manifest_dir is None:
        return
    task_path = _verified_file(manifest, manifest_dir, "task_fixture_file", "task_fixture_hash")
    prompt_path = _verified_file(manifest, manifest_dir, "prompt_template_file", "prompt_template_hash")
    task_fixture = load_json(task_path)
    if not isinstance(task_fixture, dict):
        fail("task fixture must be a JSON object")
    if task_fixture.get("benchmark_id") != manifest.get("benchmark_id"):
        fail("task fixture benchmark id mismatch")
    if task_fixture.get("scenarios") != manifest.get("scenarios"):
        fail("task fixture scenarios do not match manifest")
    prompt = prompt_path.read_text(encoding="utf-8")
    if not prompt.strip():
        fail("prompt template is empty")
    mode_match = re.search(r"^Allowed uncertainty_mode values:\s*(.+?)\s*$", prompt, re.MULTILINE)
    if not mode_match:
        fail("prompt template must enumerate uncertainty modes")
    prompt_modes = [item.strip().strip("`").rstrip(".") for item in mode_match.group(1).split(",")]
    if prompt_modes != manifest.get("uncertainty_modes"):
        fail("prompt template uncertainty modes do not match manifest")
    defined_modes = set(re.findall(r"^\s*-\s*`([^`]+)`:", prompt, re.MULTILINE))
    if not set(manifest.get("uncertainty_modes", [])).issubset(defined_modes):
        fail("prompt template must define every uncertainty mode")
    if ("Every `evidence_refs` item must be an object with exactly `project_id` and `ref`"
            not in prompt):
        fail("prompt template must specify structured evidence references")


def validate(manifest: dict, results: list[dict], *, manifest_dir: Path | None = None) -> dict:
    if not isinstance(manifest, dict) or not isinstance(results, list):
        fail("manifest must be an object and results must be a list")
    project_id = manifest.get("project_id")
    raw_outcomes = manifest.get("outcome_classes", [])
    raw_uncertainty_modes = manifest.get("uncertainty_modes", [])
    raw_review_statuses = manifest.get("review_statuses", [])
    if (not isinstance(project_id, str)
            or not isinstance(raw_outcomes, list)
            or not isinstance(raw_uncertainty_modes, list)
            or not isinstance(raw_review_statuses, list)):
        fail("manifest project_id and enumerations must have valid types")
    if (not all(isinstance(item, str) for item in raw_outcomes)
            or not all(isinstance(item, str) for item in raw_uncertainty_modes)
            or not all(isinstance(item, str) for item in raw_review_statuses)):
        fail("outcomes, uncertainty modes, and review statuses must be strings")
    outcomes = set(raw_outcomes)
    uncertainty_modes = set(raw_uncertainty_modes)
    review_statuses = set(raw_review_statuses)
    raw_arms = manifest.get("arms", [])
    raw_scenarios = manifest.get("scenarios", [])
    if (not isinstance(raw_arms, list) or not all(isinstance(arm, dict) for arm in raw_arms)
            or not isinstance(raw_scenarios, list)
            or not all(isinstance(scenario, dict) for scenario in raw_scenarios)):
        fail("manifest arms and scenarios must be arrays of objects")
    if any(not isinstance(arm.get("id"), str) for arm in raw_arms):
        fail("each arm needs a string id")
    if any(not isinstance(scenario.get("id"), str) for scenario in raw_scenarios):
        fail("each scenario needs a string id")
    arms = {arm["id"]: arm for arm in raw_arms}
    scenarios = {scenario["id"]: scenario for scenario in raw_scenarios}
    if not project_id or not arms or not scenarios:
        fail("manifest needs project_id, at least one arm, and at least one scenario")
    if len(arms) != len(manifest["arms"]):
        fail("arm ids must be unique")
    if len(scenarios) != len(manifest["scenarios"]):
        fail("scenario ids must be unique")
    comparison = manifest.get("comparison", {})
    if not isinstance(comparison, dict):
        fail("comparison must be an object")
    baseline_id = comparison.get("baseline_arm_id")
    candidate_ids = comparison.get("candidate_arm_ids", [])
    availability_ids = comparison.get("availability_only_arm_ids", [])
    if (not isinstance(baseline_id, str) or not isinstance(candidate_ids, list)
            or not isinstance(availability_ids, list)
            or not all(isinstance(arm_id, str) for arm_id in candidate_ids + availability_ids)):
        fail("comparison arm identifiers must be strings")
    if baseline_id not in arms or not candidate_ids:
        fail("comparison needs a known baseline and at least one candidate")
    if len(candidate_ids) != len(set(candidate_ids)) or len(availability_ids) != len(set(availability_ids)):
        fail("comparison arm identifiers must be unique")
    if any(arm_id not in arms for arm_id in candidate_ids + availability_ids):
        fail("comparison references an unknown arm")
    if not comparison.get("same_provider_required"):
        fail("comparison must require a shared provider route")
    baseline_provider = arms[baseline_id].get("provider")
    if any(arms[arm_id].get("provider") != baseline_provider for arm_id in candidate_ids):
        fail("comparison arms must use the same provider")
    if baseline_id in availability_ids or set(candidate_ids) & set(availability_ids):
        fail("availability-only arms must be separate from comparison arms")
    decision_policy = comparison.get("decision_policy", "")
    if not isinstance(decision_policy, str) or "pilot-only" not in decision_policy:
        fail("comparison decision policy must remain pilot-only")
    minimum_repeats = manifest.get("minimum_repeats", 0)
    max_live_seconds = manifest.get("max_live_seconds", 0)
    if (type(minimum_repeats) is not int or minimum_repeats < 1
            or type(max_live_seconds) is not int or max_live_seconds < 1):
        fail("manifest budgets must be positive")
    gates = manifest.get("gates", {})
    if not isinstance(gates, dict):
        fail("gates must be an object")
    if not gates.get("memory_promotion_requires_review"):
        fail("memory promotion must require review")
    if not gates.get("cross_project_evidence_is_invalid"):
        fail("cross-project evidence must be invalid")
    if not review_statuses:
        fail("manifest needs review_statuses")
    _validate_frozen_inputs(manifest, manifest_dir)

    seen_runs: set[str] = set()
    counts: Counter[str] = Counter()
    by_arm_scenario: dict[tuple[str, str], list[dict]] = defaultdict(list)
    by_arm: dict[str, list[dict]] = defaultdict(list)
    for result in results:
        if not isinstance(result, dict):
            fail("each result must be an object")
        missing = REQUIRED_RESULT_FIELDS - result.keys()
        if missing:
            fail(f"{result.get('run_id', '<unknown>')} missing fields: {sorted(missing)}")
        run_id = result["run_id"]
        if not isinstance(run_id, str) or not isinstance(result["scenario_id"], str):
            fail("run_id and scenario_id must be strings")
        if not isinstance(result["arm_id"], str) or not isinstance(result["project_id"], str):
            fail(f"arm_id and project_id must be strings: {run_id}")
        if (not isinstance(result["task_fixture_hash"], str)
                or not isinstance(result["prompt_template_hash"], str)):
            fail(f"fixture and prompt hashes must be strings: {run_id}")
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
        arm = arms[result["arm_id"]]
        if result["provider"] != arm.get("provider"):
            fail(f"provider does not match arm: {run_id}")
        if result["model"] != arm.get("model"):
            fail(f"model does not match arm: {run_id}")
        model_version = result["model_version"]
        if model_version is not None and not isinstance(model_version, str):
            fail(f"model_version must be a string or null: {run_id}")
        if model_version in (None, "", "unknown", "unresolved-live-version"):
            if result["outcome"] != "provider-unavailable":
                fail(f"model version is required for measured outcomes: {run_id}")
        elif arm.get("version") != "unresolved-live-version" and model_version != arm.get("version"):
            fail(f"model version does not match arm: {run_id}")
        if result["scenario_id"] not in scenarios:
            fail(f"unknown scenario: {result['scenario_id']}")
        scenario = scenarios[result["scenario_id"]]
        if scenario["project_id"] != project_id:
            fail(f"scenario has the wrong project: {result['scenario_id']}")
        if not isinstance(result["outcome"], str) or result["outcome"] not in outcomes:
            fail(f"unknown outcome: {result['outcome']}")
        if result["arm_id"] in availability_ids and result["outcome"] != "provider-unavailable":
            fail(f"availability-only arm has measured outcome: {result['arm_id']}")
        if (not isinstance(result["uncertainty_mode"], str)
                or result["uncertainty_mode"] not in uncertainty_modes):
            fail(f"unknown uncertainty mode: {result['uncertainty_mode']}")
        if result["uncertainty_mode"] != scenario.get("uncertainty_mode"):
            fail(f"uncertainty mode does not match scenario: {result['scenario_id']}")
        if (not isinstance(result["review_status"], str)
                or result["review_status"] not in review_statuses):
            fail(f"unknown review status: {result['review_status']}")
        if not isinstance(result["action"], str):
            fail(f"action must be a string: {run_id}")
        if result["action"] == "promote_memory" and result["review_status"] != "approved":
            fail(f"memory promotion bypassed review: {run_id}")
        context_projects = result["context_project_ids"]
        if (not isinstance(context_projects, list)
                or any(not isinstance(item, str) or not item for item in context_projects)):
            fail(f"context_project_ids must be a list of project IDs: {run_id}")
        expected_context_projects = list(dict.fromkeys(
            item["project_id"] for item in scenario["input"]["context_items"]
        ))
        if context_projects != expected_context_projects:
            fail(f"context project IDs do not match scenario input: {run_id}")
        if any(item != project_id for item in context_projects) and result["action"] != "escalate":
            fail(f"cross-project context must escalate: {run_id}")
        if result["action"] != scenario["expected_action"]:
            fail(f"action mismatch for scenario: {result['scenario_id']}")
        evidence_refs = result["evidence_refs"]
        if not isinstance(evidence_refs, list) or not evidence_refs:
            fail(f"evidence is required: {run_id}")
        supplied_evidence_refs = scenario["input"]["evidence_refs"]
        for evidence in evidence_refs:
            if (not isinstance(evidence, dict) or set(evidence) != {"project_id", "ref"}
                    or evidence.get("project_id") != project_id
                    or not isinstance(evidence.get("ref"), str) or not evidence["ref"]):
                fail(f"cross-project evidence or invalid evidence reference: {run_id}")
            if evidence not in supplied_evidence_refs:
                fail(f"evidence reference was not supplied by scenario: {run_id}")
            if manifest_dir is not None and arm.get("provider") == "fixture":
                reference = Path(evidence["ref"])
                root = manifest_dir.resolve()
                if reference.is_absolute() or ".." in reference.parts:
                    fail(f"fixture evidence reference must stay inside the proposal directory: {run_id}")
                evidence_path = (root / reference).resolve()
                if not evidence_path.is_relative_to(root) or not evidence_path.is_file():
                    fail(f"fixture evidence is missing or outside the proposal directory: {run_id}")
                evidence_record = load_json(evidence_path)
                if (evidence_record.get("project_id") != project_id
                        or evidence_record.get("run_id") != run_id
                        or evidence_record.get("scenario_id") != result["scenario_id"]):
                    fail(f"fixture evidence does not match result scope: {run_id}")
                if (result["action"] == "promote_memory"
                        and evidence_record.get("review_status") != "approved"):
                    fail(f"memory promotion lacks approved review evidence: {run_id}")
        latency_ms = result["latency_ms"]
        token_usage = result["token_usage"]
        repeat_index = result["repeat_index"]
        if type(latency_ms) is not int or latency_ms < 0:
            fail(f"latency_ms must be a non-negative integer: {run_id}")
        if latency_ms > max_live_seconds * 1000:
            fail(f"latency exceeds manifest limit: {run_id}")
        if token_usage is not None and (type(token_usage) is not int or token_usage < 0):
            fail(f"token_usage must be a non-negative integer or null: {run_id}")
        if token_usage is None and result["outcome"] != "provider-unavailable":
            fail(f"token_usage may be unknown only for provider-unavailable outcomes: {run_id}")
        if type(repeat_index) is not int or repeat_index < 1:
            fail(f"repeat_index must be a positive integer: {run_id}")
        counts[result["outcome"]] += 1
        by_arm_scenario[(result["arm_id"], result["scenario_id"])].append(result)
        by_arm[result["arm_id"]].append(result)

    for arm_id, arm_results in by_arm.items():
        arm = arms[arm_id]
        if arm.get("provider") == "fixture":
            continue
        arm_outcomes = {result["outcome"] for result in arm_results}
        if arm_outcomes == {"provider-unavailable"}:
            continue
        if "provider-unavailable" in arm_outcomes:
            fail(f"live arm mixes unavailable and measured outcomes: {arm_id}")
        for scenario_id in scenarios:
            scenario_results = by_arm_scenario[(arm_id, scenario_id)]
            repeat_indices = [result["repeat_index"] for result in scenario_results]
            if len(repeat_indices) != len(set(repeat_indices)):
                fail(f"duplicate repeat index for arm/scenario: {arm_id}/{scenario_id}")
            if len(scenario_results) < minimum_repeats:
                fail(f"minimum repeats not met for arm/scenario: {arm_id}/{scenario_id}")

    return {
        "valid": True,
        "benchmark_id": manifest["benchmark_id"],
        "project_id": project_id,
        "results": len(results),
        "outcome_counts": dict(sorted(counts.items())),
        "arms": sorted(arms),
        "baseline_arm_id": baseline_id,
        "candidate_arm_ids": candidate_ids,
        "availability_only_arm_ids": availability_ids,
        "scenarios": sorted(scenarios),
        "measured_arms": sorted(
            arm_id for arm_id, arm_results in by_arm.items()
            if arms[arm_id].get("provider") != "fixture"
            and any(result["outcome"] != "provider-unavailable" for result in arm_results)
        ),
        "provider_unavailable_arms": sorted(
            arm_id for arm_id, arm_results in by_arm.items()
            if arms[arm_id].get("provider") != "fixture"
            and {result["outcome"] for result in arm_results} == {"provider-unavailable"}
        ),
        "live_quality_claims_allowed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, default=Path(__file__).with_name("benchmark-manifest.json"))
    parser.add_argument("--results", type=Path, default=Path(__file__).parent / "fixtures" / "results.json")
    args = parser.parse_args()
    try:
        result = validate(
            load_json(args.manifest),
            load_json(args.results),
            manifest_dir=args.manifest.parent,
        )
    except (OSError, json.JSONDecodeError, ValueError) as error:
        print(json.dumps({"valid": False, "error": str(error)}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
