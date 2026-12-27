"""Paired profile reports are exercised through the benchmark CLI contract."""

import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "tools" / "benchmark_harness_outcomes.py"
SCENARIOS = ROOT / "examples" / "harness-outcomes-2026" / "scenarios.json"
SEED = ROOT / "tests" / "fixtures" / "outcome-benchmark" / "seed.json"


def run_driver(*args):
    return subprocess.run([sys.executable, str(DRIVER), *map(str, args)],
                          cwd=ROOT, capture_output=True, text=True, check=False)


def measured_rows():
    seed = json.loads(SEED.read_text(encoding="utf-8"))
    scenarios = json.loads(SCENARIOS.read_text(encoding="utf-8"))
    environment = "e" * 64
    rows = []
    for case in scenarios["cases"]:
        kind = case["class"]
        manifest_path = SEED.parent / seed["fixture_roots"][kind] / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_case = next(item for item in manifest["cases"] if item["case"] == case["id"])
        label = ("live_browser" if kind == "ui" else
                 "live_native_ui" if manifest_case.get("requires_live_native_ui") is True else
                 "live_model")
        for variant in ("baseline", "candidate"):
            for repeat in (1, 2, 3):
                rows.append({
                    "case": case["id"], "variant": variant, "repeat": repeat, "label": label,
                    "profile": "luna", "workers": 1,
                    "fixture_hash": seed["fixture_sha256_by_kind"][kind],
                    "oracle_hash": seed["oracle_sha256_by_kind"][kind],
                    "catalogue_hash": seed["catalogue_sha256"], "environment_hash": environment,
                    "adapter_hash": "1" * 64,
                    "harness_hash": ("a" if variant == "baseline" else "b") * 64,
                    "model": "synthetic-model", "versions": {"adapter": "fixture-v1"},
                    "status": "accepted" if variant == "baseline" else "rejected",
                    "accepted": variant == "baseline",
                    "attempts": 2 if variant == "baseline" else 1,
                    "retries": 1 if variant == "baseline" else 0,
                    "latency_seconds": 4 + repeat if variant == "baseline" else 8 + repeat,
                    "human_correction_minutes": None if variant == "baseline" else 3,
                    "usage": {"prompt_tokens": None, "completion_tokens": None,
                              "total_tokens": None if variant == "baseline" else 9,
                              "cost_usd": None, "coverage": "unknown" if variant == "baseline" else "partial"},
                })
    return rows


def write_rows(path, rows):
    path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
                    encoding="utf-8")


def report(results, output):
    return run_driver("report", "--results", results, "--output", output,
                      "--seed", SEED, "--scenarios", SCENARIOS,
                      "--baseline-profile", "luna", "--candidate-profile", "luna",
                      "--baseline-workers", "1", "--candidate-workers", "1")


def test_complete_same_profile_pair_report_keeps_harness_hashes_per_variant(tmp_path):
    results, output = tmp_path / "rows.jsonl", tmp_path / "report.json"
    write_rows(results, measured_rows())

    result = report(results, output)
    document = json.loads(output.read_text(encoding="utf-8"))

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["status"] == "complete"
    assert document["status"] == "complete"
    assert document["matched_scenarios"] == 12
    assert document["matched_observations"] == 36
    assert document["variants"]["baseline"]["profile"] == "luna"
    assert document["variants"]["candidate"]["profile"] == "luna"
    assert document["variants"]["baseline"]["harness_hashes"] == ["a" * 64]
    assert document["variants"]["candidate"]["harness_hashes"] == ["b" * 64]
    assert document["variants"]["baseline"]["classes"]["software"]["denominator"] == 12
    assert document["variants"]["candidate"]["classes"]["software"]["denominator"] == 12
    assert document["variants"]["candidate"]["latency_p95_seconds"]["exploratory"] is True
    assert document["variants"]["candidate"]["human_correction_minutes"] == 108


def test_partial_or_ambiguous_pair_coverage_cannot_report_complete(tmp_path):
    rows = measured_rows()
    rows = [row for row in rows if not (
        row["variant"] == "candidate" and row["case"] == "CODE-01" and row["repeat"] == 3
    )]
    duplicate = next(row for row in rows if row["variant"] == "baseline"
                     and row["case"] == "UI-01" and row["repeat"] == 1)
    rows.append(duplicate)
    results, output = tmp_path / "rows.jsonl", tmp_path / "report.json"
    write_rows(results, rows)

    result = report(results, output)
    document = json.loads(output.read_text(encoding="utf-8"))

    assert result.returncode == 2
    assert json.loads(result.stdout)["status"] == "incomplete"
    assert document["status"] == "incomplete"
    assert {tuple(item.values()) for item in document["coverage"]["candidate_missing"]} == {
        ("CODE-01", 3)
    }
    assert document["coverage"]["baseline_duplicates"] == [{"case": "UI-01", "repeat": 1}]


def test_adapter_or_tool_version_drift_breaks_pair_comparability(tmp_path):
    rows = measured_rows()
    candidate = next(row for row in rows if row["variant"] == "candidate"
                     and row["case"] == "APP-01" and row["repeat"] == 1)
    candidate["adapter_hash"] = "2" * 64
    candidate["versions"] = {"adapter": "fixture-v2"}
    results, output = tmp_path / "rows.jsonl", tmp_path / "report.json"
    write_rows(results, rows)

    result = report(results, output)
    document = json.loads(output.read_text(encoding="utf-8"))

    assert result.returncode == 2
    assert document["status"] == "incomplete"
    mismatch = next(item for item in document["coverage"]["mismatched_inputs"]
                    if item["case"] == "APP-01" and item["repeat"] == 1)
    assert "adapter_hash" in mismatch["fields"]
    assert "versions" in mismatch["fields"]


def test_contradictory_or_invalid_measurement_fields_cannot_report_complete(tmp_path):
    rows = measured_rows()
    candidate = next(row for row in rows if row["variant"] == "candidate"
                     and row["case"] == "APP-01" and row["repeat"] == 1)
    candidate["accepted"] = True
    candidate["attempts"] = -1
    candidate["latency_seconds"] = -1
    candidate["usage"]["coverage"] = "complete"
    candidate["human_correction_minutes"] = -1
    results, output = tmp_path / "rows.jsonl", tmp_path / "report.json"
    write_rows(results, rows)

    result = report(results, output)
    document = json.loads(output.read_text(encoding="utf-8"))

    assert result.returncode == 2
    assert document["status"] == "incomplete"
    invalid = next(item for item in document["coverage"]["invalid_rows"]
                   if item["variant"] == "candidate" and item["case"] == "APP-01")
    assert "accepted_status" in invalid["reasons"]
    assert "attempts" in invalid["reasons"]
    assert "latency_seconds" in invalid["reasons"]
    assert "usage_complete_missing_tokens" in invalid["reasons"]
    assert "human_correction_minutes" in invalid["reasons"]
