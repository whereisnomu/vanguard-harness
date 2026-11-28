"""Contract tests for the repeatable local browser benchmark."""

import importlib.util
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "benchmark-fast-browser.py"
SPEC = importlib.util.spec_from_file_location("fast_browser_benchmark", SCRIPT)
benchmark = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(benchmark)


def test_benchmark_compares_the_same_workflow_and_counts_tool_calls():
    runs = benchmark.workflows("http://127.0.0.1:8000/")
    sequential = runs["screenshot-sequential"]
    batched = runs["accessible-batch"]
    sequential_actions = [step for batch in sequential for step in batch if step["action"] != "screenshot"]
    assert sequential_actions == batched[0]
    assert len(sequential) == 5
    assert sum(step["action"] == "screenshot" for batch in sequential for step in batch) == 5
    assert len(batched) == 1
    assert not any(step["action"] == "screenshot" for step in batched[0])


def test_benchmark_uses_medians_and_reports_relative_call_savings():
    rows = [
        {"mode": "screenshot-sequential", "elapsed_ms": 900, "browser_ms": 700,
         "tool_calls": 5, "screenshots": 5, "accessible_snapshots": 5, "response_bytes": 5000},
        {"mode": "screenshot-sequential", "elapsed_ms": 1100, "browser_ms": 900,
         "tool_calls": 5, "screenshots": 5, "accessible_snapshots": 5, "response_bytes": 7000},
        {"mode": "accessible-batch", "elapsed_ms": 300, "browser_ms": 250,
         "tool_calls": 1, "screenshots": 0, "accessible_snapshots": 1, "response_bytes": 500},
    ]
    summary = benchmark.summarize(rows)
    assert summary["screenshot-sequential"]["elapsed_ms"] == 1000
    assert summary["accessible-batch"]["tool_calls"] == 1
    assert summary["tool_call_reduction_pct"] == 80
    assert summary["latency_ratio"] == 3.33
