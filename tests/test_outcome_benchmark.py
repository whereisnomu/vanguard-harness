import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "tools" / "benchmark_harness_outcomes.py"
SCENARIOS = ROOT / "examples" / "harness-outcomes-2026" / "scenarios.json"
SEED = ROOT / "tests" / "fixtures" / "outcome-benchmark" / "seed.json"


def run_driver(*args):
    return subprocess.run(
        [sys.executable, str(DRIVER), *map(str, args)],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )


def test_dry_run_records_bounded_baseline_without_inference(tmp_path):
    output = tmp_path / "run.jsonl"
    result = run_driver("baseline", "--seed", SEED, "--scenarios", SCENARIOS,
                        "--output", output)
    assert result.returncode == 0, result.stderr
    rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 12
    assert {row["label"] for row in rows} == {"offline_fixture"}
    expected_live_labels = {
        **{f"CODE-{index:02d}": "live_model" for index in range(1, 5)},
        **{f"UI-{index:02d}": "live_browser" for index in range(1, 5)},
        "APP-01": "live_native_ui", "APP-02": "live_model",
        "APP-03": "live_native_ui", "APP-04": "live_model",
    }
    assert {row["case"]: row["expected_live_label"] for row in rows} == expected_live_labels
    assert all(row["status"] == "planned" for row in rows)
    assert all(row["usage"] == {"prompt_tokens": None, "completion_tokens": None,
                                 "total_tokens": None, "cost_usd": None,
                                 "coverage": "unknown"} for row in rows)


def test_live_mode_without_backend_blocks_without_fallback(tmp_path):
    result = run_driver("baseline", "--live", "--seed", SEED, "--scenarios", SCENARIOS,
                        "--output", tmp_path / "run.jsonl")
    assert result.returncode == 2
    assert "backend" in result.stderr.lower()
    assert not (tmp_path / "run.jsonl").exists()


def test_paired_mode_expands_all_cases_variants_and_repeats(tmp_path):
    output = tmp_path / "paired.jsonl"
    result = run_driver("paired", "--seed", SEED, "--scenarios", SCENARIOS,
                        "--output", output)
    assert result.returncode == 0, result.stderr
    rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 72
    assert {(row["variant"], row["repeat"]) for row in rows} == {
        (variant, repeat) for variant in ("baseline", "candidate") for repeat in range(1, 4)
    }
    assert all(row["status"] == "planned" for row in rows)
    for case in {row["case"] for row in rows}:
        for repeat in (1, 2, 3):
            pair = [row for row in rows if row["case"] == case and row["repeat"] == repeat]
            assert len(pair) == 2
            assert pair[0]["fixture_hash"] == pair[1]["fixture_hash"]
            assert pair[0]["oracle_hash"] == pair[1]["oracle_hash"]
            assert pair[0]["environment_hash"] == pair[1]["environment_hash"]


def test_adapter_fingerprint_is_reported_by_the_live_cli(tmp_path):
    adapter = tmp_path / "adapter.py"
    adapter.write_text(
        "import json,sys\nrequest=json.load(sys.stdin)\n"
        "print(json.dumps({'status':'accepted','label':request['label'],'result_ref':request['case'],"
        "'attempts':1,'retries':0,'latency_seconds':0.01}))\n",
        encoding="utf-8")
    environment = tmp_path / "environment.json"
    environment.write_text('{"platform":"synthetic-test"}\n', encoding="utf-8")
    harness = tmp_path / "harness"
    harness.mkdir()
    common = ["baseline", "--live", "--seed", SEED, "--scenarios", SCENARIOS,
              "--baseline-profile", "same-route", "--model", "synthetic-model",
              "--versions", '{"adapter":"fixture-v1"}', "--environment", environment,
              "--baseline-root", harness, "--baseline-adapter",
              json.dumps([str(Path(sys.executable).resolve()), str(adapter)])]

    first = tmp_path / "first.jsonl"
    first_result = run_driver(*common, "--output", first)
    first_rows = [json.loads(line) for line in first.read_text(encoding="utf-8").splitlines()]
    adapter.write_text(adapter.read_text(encoding="utf-8").replace("accepted", "rejected"),
                       encoding="utf-8")
    second = tmp_path / "second.jsonl"
    second_result = run_driver(*common, "--output", second)
    second_rows = [json.loads(line) for line in second.read_text(encoding="utf-8").splitlines()]

    assert first_result.returncode == second_result.returncode == 0
    assert len(first_rows) == len(second_rows) == 12
    first_hashes = {row["adapter_hash"] for row in first_rows}
    second_hashes = {row["adapter_hash"] for row in second_rows}
    assert len(first_hashes) == len(second_hashes) == 1
    assert first_hashes.isdisjoint(second_hashes)


@pytest.mark.parametrize(("measurements", "message"), [
    ({"attempts": 0, "retries": 0, "latency_seconds": 1}, "attempts >= 1"),
    ({"attempts": 1, "retries": 1, "latency_seconds": 1}, "retries from 0"),
    ({"attempts": 1, "retries": 0, "latency_seconds": -1}, "latency_seconds"),
    ({"attempts": 1, "retries": 0, "latency_seconds": 1,
      "usage": {"coverage": "complete"}}, "complete usage requires"),
    ({"attempts": 1, "retries": 0, "latency_seconds": 1,
      "human_correction_minutes": -1}, "human_correction_minutes"),
])
def test_live_adapter_rejects_malformed_measurements(tmp_path, measurements, message):
    adapter = tmp_path / "adapter.py"
    payload = {"status": "accepted", "result_ref": "case", **measurements}
    adapter.write_text(
        "import json,sys\nrequest=json.load(sys.stdin)\n"
        f"request.update({payload!r})\nprint(json.dumps(request))\n", encoding="utf-8")
    environment = tmp_path / "environment.json"
    environment.write_text('{"platform":"synthetic-test"}\n', encoding="utf-8")
    harness = tmp_path / "harness"
    harness.mkdir()
    output = tmp_path / "run.jsonl"
    common = ["baseline", "--live", "--seed", SEED, "--scenarios", SCENARIOS,
              "--baseline-profile", "same-route", "--model", "synthetic-model",
              "--versions", '{"adapter":"fixture-v1"}', "--environment", environment,
              "--baseline-root", harness, "--baseline-adapter",
              json.dumps([str(Path(sys.executable).resolve()), str(adapter)])]

    result = run_driver(*common, "--output", output)

    assert result.returncode == 2
    assert message in result.stderr
    assert not output.exists()


def test_fixture_mutation_is_rejected_against_the_frozen_seed(tmp_path):
    inputs = tmp_path / "inputs"
    shutil.copytree(SEED.parent, inputs)
    fixture = inputs / "frozen" / "software" / "CODE-01.prompt"
    fixture.write_text(fixture.read_text(encoding="utf-8") + "changed\n", encoding="utf-8")
    output = tmp_path / "result.jsonl"

    result = run_driver("baseline", "--seed", inputs / "seed.json", "--scenarios", SCENARIOS,
                        "--output", output)

    assert result.returncode == 2
    assert "frozen fixture hash" in result.stderr.lower()
    assert not output.exists()


def test_fixture_link_is_rejected_before_benchmark_execution(tmp_path):
    inputs = tmp_path / "inputs"
    shutil.copytree(SEED.parent, inputs)
    target = tmp_path / "external.txt"
    target.write_text("outside fixture tree\n", encoding="utf-8")
    link = inputs / "frozen" / "software" / "external.txt"
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError) as error:
        pytest.skip(f"filesystem does not permit symlink creation: {error}")
    output = tmp_path / "result.jsonl"

    result = run_driver("baseline", "--seed", inputs / "seed.json", "--scenarios", SCENARIOS,
                        "--output", output)

    assert result.returncode == 2
    assert "fixture contains a link" in result.stderr.lower()
    assert not output.exists()
