import json
import subprocess
import sys


def test_native_comparison_reports_full_path():
    run = subprocess.run([sys.executable, "tools/benchmark_agent_speed.py", "compare",
                          "--scenario", "native"], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    report = json.loads(run.stdout)
    assert report["default"] == "python"
    assert report["fallback"]
    assert len(report["rows"]) == 5
    for row in report["rows"]:
        assert set(row["python"]) == {"cold", "warm", "update"}
        if report["available"]:
            assert row["equivalent"]
            assert min(row["rust"].values()) > 0
