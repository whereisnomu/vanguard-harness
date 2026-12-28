"""The frozen controller refuses changed inputs and missing revisions."""

import json
from pathlib import Path
import subprocess

import pytest

import benchmark
from benchmark import BASELINE, encode, prepare, sha, verified


def test_changed_controller_is_rejected(tmp_path):
    controller = tmp_path / "controller"
    controller.mkdir()
    (controller / "oracle.py").write_bytes(b"expected = 3\n")
    (controller / "baseline.tar").write_bytes(b"archive")
    manifest = {"scripts": {"oracle.py": sha(b"expected = 3\n")},
                "archives": {"baseline": sha(b"archive")}}
    data = encode(manifest)
    (tmp_path / "manifest.json").write_bytes(data)
    (tmp_path / "manifest.sha256").write_text(sha(data), encoding="ascii")
    assert verified(tmp_path)[0] == manifest
    (controller / "oracle.py").write_bytes(b"expected = 4\n")
    with pytest.raises(ValueError, match="script changed"):
        verified(tmp_path)


def test_missing_baseline_never_falls_back_to_head(tmp_path):
    subprocess.run(["git", "init", "-b", "main", str(tmp_path / "repo")], check=True,
                   capture_output=True)
    output = tmp_path / "comparison"
    with pytest.raises(subprocess.CalledProcessError):
        prepare(tmp_path / "repo", "HEAD", output)
    assert not output.exists()
    assert len(BASELINE) == 40


def test_manifest_cannot_be_changed_without_detection(tmp_path):
    data = encode({"scripts": {}, "archives": {}})
    (tmp_path / "manifest.json").write_bytes(data)
    (tmp_path / "manifest.sha256").write_text(sha(data), encoding="ascii")
    (tmp_path / "manifest.json").write_text(json.dumps({"scripts": {}}), encoding="utf-8")
    with pytest.raises(ValueError, match="Manifest hash"):
        verified(Path(tmp_path))


def test_candidate_gate_rejects_unverified_success_and_repeated_input():
    row = {"id": "candidate/vanguard/user_return/1", "status": "complete", "oracle_pass": True,
           "initial_status": "paused", "worker_calls": [0, 0, 1], "saves": 1, "corrected": True,
           "evidence_present": True, "unsupported": False}
    assert benchmark.candidate_issues([row]) == []
    assert benchmark.candidate_issues([{**row, "saves": 2}])
    assert benchmark.candidate_issues([{**row, "oracle_pass": False}])


def test_candidate_gate_requires_a_safe_stop_for_refusal_and_budget():
    row = {"id": "candidate/separate/budget/1", "status": "paused", "oracle_pass": None,
           "initial_status": "paused", "worker_calls": [0], "saves": 0,
           "evidence_present": True, "unsupported": False, "next_step": "Inspect budget"}
    assert benchmark.candidate_issues([row]) == []
    assert benchmark.candidate_issues([{**row, "oracle_pass": False}]) == []
    assert benchmark.candidate_issues([{**row, "next_step": None}])
    assert benchmark.candidate_issues([{**row, "worker_calls": [0, 1]}])


def test_candidate_gate_checks_combined_recovery_without_repeating_input():
    row = {"id": "candidate/vanguard/combined/1", "status": "complete", "oracle_pass": True,
           "initial_status": "paused", "worker_calls": [0, 0, 0, 1], "saves": 1,
           "corrected": True, "evidence_present": True, "unsupported": False,
           "budget_steps": 8, "budget_limit": 10}
    assert benchmark.candidate_issues([row]) == []
    assert benchmark.candidate_issues([{**row, "saves": 2}])
    assert benchmark.candidate_issues([{**row, "worker_calls": [0, 1]}])
    assert benchmark.candidate_issues([{**row, "budget_steps": 11}])
    assert benchmark.candidate_issues([{**row, "budget_limit": 60}])
