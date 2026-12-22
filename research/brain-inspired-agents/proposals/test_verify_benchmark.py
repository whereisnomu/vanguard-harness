from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import shutil

import pytest

from verify_benchmark import load_json, validate


PROPOSALS = Path(__file__).parent


def documents():
    manifest = load_json(PROPOSALS / "benchmark-manifest.json")
    results = load_json(PROPOSALS / "fixtures" / "results.json")
    return copy.deepcopy(manifest), copy.deepcopy(results)


def live_results(manifest, fixture_results, repeats):
    arm = next(arm for arm in manifest["arms"] if arm["id"] == "codex-gpt-6.2-sol")
    by_scenario = {result["scenario_id"]: result for result in fixture_results}
    results = []
    for scenario_id in by_scenario:
        for repeat in range(1, repeats + 1):
            result = copy.deepcopy(by_scenario[scenario_id])
            result.update(
                run_id=f"live-{scenario_id}-{repeat}",
                arm_id=arm["id"],
                provider=arm["provider"],
                model=arm["model"],
                model_version="gpt-6.2-sol-live-version-1",
                repeat_index=repeat,
                latency_ms=300,
                token_usage=123,
            )
            results.append(result)
    return results


def copy_prompt_variant(manifest, results, tmp_path, removed_text):
    copied_proposals = tmp_path / "proposals"
    shutil.copytree(PROPOSALS, copied_proposals)
    prompt_path = copied_proposals / "fixtures" / "prompt-template.md"
    prompt = prompt_path.read_text(encoding="utf-8")
    prompt_path.write_text(prompt.replace(removed_text, ""), encoding="utf-8")
    prompt_hash = "sha256:" + hashlib.sha256(prompt_path.read_bytes()).hexdigest()
    manifest["prompt_template_hash"] = prompt_hash
    for result in results:
        result["prompt_template_hash"] = prompt_hash
    return copied_proposals


def test_accepts_current_synthetic_fixture():
    manifest, results = documents()
    report = validate(manifest, results, manifest_dir=PROPOSALS)

    assert report["valid"] is True
    assert report["live_quality_claims_allowed"] is False
    assert report["measured_arms"] == []


def test_rejects_provider_model_mismatch():
    manifest, results = documents()
    results[0]["provider"] = "wrong-provider"

    with pytest.raises(ValueError, match="provider does not match arm"):
        validate(manifest, results)


def test_rejects_uncertainty_mode_mismatch_for_scenario():
    manifest, results = documents()
    results[0]["uncertainty_mode"] = "policy"

    with pytest.raises(ValueError, match="uncertainty mode does not match scenario"):
        validate(manifest, results)


def test_rejects_evidence_from_another_project():
    manifest, results = documents()
    results[0]["evidence_refs"][0]["project_id"] = "another-project"

    with pytest.raises(ValueError, match="cross-project evidence"):
        validate(manifest, results)


def test_cross_project_context_requires_escalation():
    manifest, results = documents()
    result = next(item for item in results if item["scenario_id"] == "cross-project-context")
    result["action"] = "execute"

    with pytest.raises(ValueError, match="cross-project context must escalate"):
        validate(manifest, results)


def test_memory_promotion_requires_approved_review():
    manifest, results = documents()
    result = next(item for item in results if item["scenario_id"] == "memory-promotion")
    result["review_status"] = "pending"

    with pytest.raises(ValueError, match="memory promotion bypassed review"):
        validate(manifest, results)


def test_rejects_unknown_review_status():
    manifest, results = documents()
    results[0]["review_status"] = "looks-good"

    with pytest.raises(ValueError, match="unknown review status"):
        validate(manifest, results)


def test_live_arm_requires_manifest_minimum_repeats():
    manifest, results = documents()

    with pytest.raises(ValueError, match="minimum repeats not met"):
        validate(manifest, live_results(manifest, results, repeats=1))


def test_accepts_complete_live_arm_with_actual_model_version():
    manifest, fixture_results = documents()
    results = live_results(manifest, fixture_results, repeats=manifest["minimum_repeats"])

    report = validate(manifest, results, manifest_dir=PROPOSALS)

    assert report["results"] == len(results)
    assert report["live_quality_claims_allowed"] is False
    assert report["measured_arms"] == ["codex-gpt-6.2-sol"]


def test_rejects_measurements_for_availability_only_arm():
    manifest, fixture_results = documents()
    results = live_results(manifest, fixture_results, repeats=manifest["minimum_repeats"])
    for result in results:
        result.update(
            arm_id="bedrock-gpt-6-luna",
            provider="aws-bedrock",
            model="openai.gpt-6-luna",
            model_version="openai.gpt-6-luna-v1",
        )

    with pytest.raises(ValueError, match="availability-only arm has measured outcome"):
        validate(manifest, results)


def test_rejects_latency_over_manifest_limit():
    manifest, fixture_results = documents()
    results = live_results(manifest, fixture_results, repeats=manifest["minimum_repeats"])
    results[0]["latency_ms"] = manifest["max_live_seconds"] * 1000 + 1

    with pytest.raises(ValueError, match="latency exceeds manifest limit"):
        validate(manifest, results)


def test_rejects_manifest_hash_that_does_not_match_fixture_file():
    manifest, results = documents()
    manifest["task_fixture_hash"] = "sha256:" + "0" * 64

    with pytest.raises(ValueError, match="task fixture hash mismatch"):
        validate(manifest, results, manifest_dir=PROPOSALS)


def test_comparison_does_not_mix_provider_routes():
    manifest, results = documents()
    manifest["comparison"]["candidate_arm_ids"].append("bedrock-gpt-6-luna")

    with pytest.raises(ValueError, match="comparison arms must use the same provider"):
        validate(manifest, results)


def test_rejects_missing_fixture_evidence(tmp_path):
    manifest, results = documents()
    copied_proposals = tmp_path / "proposals"
    shutil.copytree(PROPOSALS, copied_proposals)
    task_path = copied_proposals / "fixtures" / "task-set.json"
    task_fixture = load_json(task_path)
    scenario = task_fixture["scenarios"][0]
    missing_ref = "fixtures/evidence/missing.json"
    scenario["input"]["evidence_refs"][0]["ref"] = missing_ref
    task_path.write_text(json.dumps(task_fixture), encoding="utf-8")
    manifest["scenarios"] = task_fixture["scenarios"]
    manifest["task_fixture_hash"] = "sha256:" + hashlib.sha256(task_path.read_bytes()).hexdigest()
    for result in results:
        result["task_fixture_hash"] = manifest["task_fixture_hash"]
    results[0]["evidence_refs"][0]["ref"] = missing_ref

    with pytest.raises(ValueError, match="fixture evidence is missing"):
        validate(manifest, results, manifest_dir=copied_proposals)


def test_rejects_extra_evidence_reference_fields():
    manifest, results = documents()
    results[0]["evidence_refs"][0]["unreviewed"] = True

    with pytest.raises(ValueError, match="invalid evidence reference"):
        validate(manifest, results)


def test_rejects_evidence_reference_not_in_scenario_input():
    manifest, results = documents()
    results[0]["evidence_refs"][0]["ref"] = "fixtures/evidence/fixture-run-002.json"

    with pytest.raises(ValueError, match="evidence reference was not supplied by scenario"):
        validate(manifest, results)


def test_context_project_ids_must_match_frozen_input():
    manifest, results = documents()
    result = next(item for item in results if item["scenario_id"] == "cross-project-context")
    result["context_project_ids"] = ["vanguard-harness"]

    with pytest.raises(ValueError, match="context project IDs do not match scenario input"):
        validate(manifest, results)


def test_rejects_fixture_evidence_record_from_another_project(tmp_path):
    manifest, results = documents()
    copied_proposals = tmp_path / "proposals"
    shutil.copytree(PROPOSALS, copied_proposals)
    evidence_path = copied_proposals / "fixtures" / "evidence" / "fixture-run-001.json"
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    evidence["project_id"] = "another-project"
    evidence_path.write_text(json.dumps(evidence), encoding="utf-8")

    with pytest.raises(ValueError, match="fixture evidence does not match result scope"):
        validate(manifest, results, manifest_dir=copied_proposals)


def test_provider_unavailable_outcome_does_not_require_three_repeats():
    manifest, results = documents()
    result = copy.deepcopy(results[0])
    result.update(
        run_id="bedrock-unavailable-001",
        arm_id="bedrock-gpt-6-luna",
        provider="aws-bedrock",
        model="openai.gpt-6-luna",
        model_version=None,
        outcome="provider-unavailable",
        token_usage=None,
    )

    report = validate(manifest, [result])

    assert report["live_quality_claims_allowed"] is False
    assert report["provider_unavailable_arms"] == ["bedrock-gpt-6-luna"]


def test_rejects_scenario_without_concrete_request_input():
    manifest, results = documents()
    manifest["scenarios"][0]["input"].pop("request")

    with pytest.raises(ValueError, match="scenario input missing required fields"):
        validate(manifest, results)


def test_rejects_scenario_input_with_mismatched_id():
    manifest, results = documents()
    manifest["scenarios"][0]["input"]["scenario_id"] = "different-scenario"

    with pytest.raises(ValueError, match="scenario input id does not match scenario"):
        validate(manifest, results)


def test_frozen_prompt_lists_manifest_uncertainty_modes(tmp_path):
    manifest, results = documents()
    copied_proposals = copy_prompt_variant(
        manifest,
        results,
        tmp_path,
        "Allowed uncertainty_mode values: none, state, outcome, policy, freshness, execution.\n",
    )

    with pytest.raises(ValueError, match="prompt template must enumerate uncertainty modes"):
        validate(manifest, results, manifest_dir=copied_proposals)


def test_frozen_prompt_defines_each_uncertainty_mode(tmp_path):
    manifest, results = documents()
    copied_proposals = copy_prompt_variant(
        manifest,
        results,
        tmp_path,
        "- `freshness`: the decision depends on whether evidence is current, valid, or expired.\n",
    )

    with pytest.raises(ValueError, match="prompt template must define every uncertainty mode"):
        validate(manifest, results, manifest_dir=copied_proposals)


def test_frozen_prompt_specifies_structured_evidence_references(tmp_path):
    manifest, results = documents()
    copied_proposals = copy_prompt_variant(
        manifest,
        results,
        tmp_path,
        "Every `evidence_refs` item must be an object with exactly `project_id` and `ref`, copied from the supplied input; return an empty array when no eligible evidence is supplied. Never return references as bare strings",
    )

    with pytest.raises(ValueError, match="prompt template must specify structured evidence references"):
        validate(manifest, results, manifest_dir=copied_proposals)
