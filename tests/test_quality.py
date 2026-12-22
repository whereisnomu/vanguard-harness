import hashlib
import json

from vanguard.cli import main
from vanguard.local_run_quality import evaluate_quality, evaluate_quality_files, quality_exit_code


CRITERIA = [
    "identity_anchor_preservation",
    "face_eyes",
    "anatomy_duplicate_limbs",
    "prompt_adherence",
]


def make_inputs(tmp_path, *, budget=0, spent=0, enabled=True):
    artifact = tmp_path / "portrait.ppm"
    artifact.write_bytes(b"P6\n1 1\n255\n\x01\x02\x03")
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    manifest = {
        "schema_version": 1,
        "enabled": enabled,
        "rubric_version": "portrait-1",
        "artifact": {
            "id": "synthetic-portrait",
            "version": 1,
            "path": str(artifact),
            "sha256": digest,
        },
        "criteria": CRITERIA,
        "revision_budget": {"limit": budget, "spent": spent},
    }
    response = {
        "schema_version": 1,
        "rubric_version": "portrait-1",
        "artifact": {"id": "synthetic-portrait", "version": 1, "sha256": digest},
        "overall": "pass",
        "criteria": [
            {
                "id": criterion,
                "verdict": "pass",
                "severity": "none",
                "confidence": 0.95,
                "evidence": {"kind": "frame"},
                "observation": "private evaluator explanation must not be returned",
            }
            for criterion in CRITERIA
        ],
    }
    return manifest, response


def test_good_artifact_is_accepted_without_leaking_path_or_observation(tmp_path):
    manifest, response = make_inputs(tmp_path)

    result = evaluate_quality(manifest, response)

    assert result["decision"] == "accepted"
    assert result["reason"] == "accepted"
    assert result["live_model_gate"] == "not_verified"
    assert result["artifact"]["sha256"] == manifest["artifact"]["sha256"]
    serialized = json.dumps(result)
    assert manifest["artifact"]["path"] not in serialized
    assert "private evaluator" not in serialized


def test_blocking_anatomy_failure_is_rejected_even_if_overall_is_pass(tmp_path):
    manifest, response = make_inputs(tmp_path)
    response["criteria"][2].update({
        "verdict": "fail",
        "severity": "blocking",
        "confidence": 0.99,
        "evidence": {"kind": "region", "x": 0, "y": 0, "width": 1, "height": 1},
    })

    result = evaluate_quality(manifest, response)

    assert result["decision"] == "rejected"
    assert result["reason"] == "blocking_criterion_failed"


def test_repairable_failure_requests_directed_revision_then_exhausts_budget(tmp_path):
    manifest, response = make_inputs(tmp_path, budget=1)
    response["criteria"][1].update({
        "verdict": "fail",
        "severity": "repairable",
        "confidence": 0.91,
        "evidence": {"kind": "region", "x": 0, "y": 0, "width": 1, "height": 1},
    })

    revise = evaluate_quality(manifest, response)
    manifest["revision_budget"]["spent"] = 1
    exhausted = evaluate_quality(manifest, response)

    assert revise["decision"] == "revise"
    assert revise["next_revision"]["criterion_ids"] == ["face_eyes"]
    assert revise["revision_budget"]["remaining"] == 1
    assert exhausted["decision"] == "rejected"
    assert exhausted["reason"] == "revision_budget_exhausted"


def test_abstain_and_low_confidence_require_review(tmp_path):
    manifest, response = make_inputs(tmp_path)
    response["criteria"][0].update({
        "verdict": "abstain",
        "severity": "insufficient_evidence",
        "confidence": 0.2,
        "evidence": None,
    })

    result = evaluate_quality(manifest, response)

    assert result["decision"] == "review_required"
    assert result["reason"] == "insufficient_evidence"


def test_invalid_or_foreign_criteria_fail_closed(tmp_path):
    manifest, response = make_inputs(tmp_path)
    response["criteria"] = response["criteria"][:-1]
    assert evaluate_quality(manifest, response)["reason"] == "criteria_missing"

    manifest, response = make_inputs(tmp_path)
    response["criteria"][0]["id"] = "not_required"
    assert evaluate_quality(manifest, response)["reason"] == "criteria_invalid"

    manifest, response = make_inputs(tmp_path)
    response["criteria"][0]["evidence"] = {"kind": "region", "x": -1, "y": 0, "width": 1, "height": 1}
    assert evaluate_quality(manifest, response)["reason"] == "evidence_invalid"


def test_digest_mismatch_and_evaluator_failure_are_safe(tmp_path):
    manifest, response = make_inputs(tmp_path)
    response["artifact"]["sha256"] = "0" * 64
    mismatch = evaluate_quality(manifest, response)
    failure = evaluate_quality(manifest, None)

    assert mismatch["reason"] == "artifact_digest_mismatch"
    assert failure["reason"] == "evaluator_failure"
    assert "exception" not in json.dumps(failure)
    assert str(tmp_path) not in json.dumps(failure)


def test_cli_and_python_adapter_return_the_same_bounded_json(tmp_path, capsys):
    manifest, response = make_inputs(tmp_path)
    (tmp_path / "harness.toml").write_text("", encoding="utf-8")
    manifest_path = tmp_path / "manifest.json"
    response_path = tmp_path / "evaluator.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    response_path.write_text(json.dumps(response), encoding="utf-8")

    assert main(["quality-evaluate", str(manifest_path), str(response_path)]) == quality_exit_code("accepted")
    cli_result = json.loads(capsys.readouterr().out)
    assert evaluate_quality_files(manifest_path, response_path) == cli_result


def test_disabled_quality_gate_is_a_backward_compatible_noop(tmp_path):
    manifest, response = make_inputs(tmp_path, enabled=False)
    response["criteria"] = []

    result = evaluate_quality(manifest, response)

    assert result["decision"] == "disabled"
    assert result["reason"] == "disabled"
    assert quality_exit_code(result["decision"]) == 0


def test_replay_is_idempotent_for_same_input(tmp_path):
    manifest, response = make_inputs(tmp_path)

    first = evaluate_quality(manifest, response)
    second = evaluate_quality(manifest, response)

    assert first == second
    assert first["input_digest"]


def test_invalid_evaluator_json_returns_safe_review(tmp_path, capsys):
    manifest, _ = make_inputs(tmp_path)
    manifest_path = tmp_path / "manifest.json"
    response_path = tmp_path / "evaluator.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    response_path.write_text('{"criteria":', encoding="utf-8")

    assert main(["quality-evaluate", str(manifest_path), str(response_path)]) == 3
    result = json.loads(capsys.readouterr().out)
    assert result["decision"] == "review_required"
    assert result["reason"] == "evaluator_response_invalid"
