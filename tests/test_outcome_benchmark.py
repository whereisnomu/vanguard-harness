import json
import subprocess
import sys
from pathlib import Path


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
