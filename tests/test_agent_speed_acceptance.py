import json
import subprocess
import sys

import pytest

from tools import benchmark_agent_speed as bench
from tools import run_agent_speed_codex as live


def test_strict_verification_rejects_missing_controller_report(tmp_path):
    run = subprocess.run([sys.executable, "tools/benchmark_agent_speed.py", "verify",
                          "--require-codex", "--report", str(tmp_path / "missing.json")],
                         capture_output=True, text=True)
    assert run.returncode != 0
    assert "missing Codex evidence" in run.stderr


@pytest.mark.parametrize("change", ["source", "checks", "accepted", "usage", "engine", "parallel", "model", "empty_limits", "new_failure"])
def test_comparison_requires_equivalent_live_runs(change):
    base = json.loads(bench.BASE.read_text())
    current = dict(base, revision="a" * 40)
    report = {}
    for label, expected in (("baseline", base), ("candidate", current)):
        samples = {
            name: [dict(source="codex", run_id=f"{label}-{name}-{i}", seconds=20, check_seconds=4,
                        sessions=2, tasks=2, retries=0, input_tokens=100, cached_input_tokens=20,
                        output_tokens=10, tool_calls=5, accepted=2, checks=dict(pytest=True, ruff=True),
                        complete=True, revision=expected["revision"], live_inputs=live.input_digest(), model="test", cli_version="test-cli", timeout=60,
                        controller_workers=1, case=name, repeat=i)
                   for i in range(5)]
            for name in base["samples"]}
        report[label] = dict(source="codex", revision=expected["revision"], engine="python",
                             automatic_parallelism=False, samples=samples,
                             config=dict(inputs=base["config"]["inputs"], profile="codex",
                                         model="test", cli_version="test-cli", live_inputs=live.input_digest(), limits={"worker_timeout": 60}))
    assert bench.verify_codex(report, base, current)["candidate"]["feature"]["seconds"]["median"] == 20
    candidate = report["candidate"]
    row = candidate["samples"]["feature"][0]
    if change == "model":
        candidate["config"]["model"] = "other"
    elif change == "new_failure":
        row["checks"]["integration"] = False
    elif change == "empty_limits":
        for run in report.values():
            run["config"]["limits"] = "unknown"
    elif change == "parallel":
        candidate["automatic_parallelism"] = True
    elif change == "engine":
        candidate["engine"] = "rust"
    else:
        row.update({"source": {"source": "fixture"}, "checks": {"checks": {"pytest": True}},
                    "accepted": {"accepted": 1}, "usage": {"tool_calls": None}}[change])
    with pytest.raises(ValueError):
        bench.verify_codex(report, base, current)


def test_evidence_revision_allows_only_committed_report_changes(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), *args], text=True).strip()
    git("init", "-b", "main")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@localhost")
    (tmp_path / "source.py").write_text("value = 1")
    git("add", ".")
    git("commit", "-m", "source")
    revision = git("rev-parse", "HEAD")
    report = {"candidate": {"revision": revision}}
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/agent-speed-acceptance.md").write_text("Evidence")
    git("add", ".")
    git("commit", "-m", "evidence")
    assert bench.evidence_revision(report, tmp_path) == revision
    (tmp_path / "source.py").write_text("value = 2")
    with pytest.raises(ValueError, match="clean"):
        bench.evidence_revision(report, tmp_path)
    git("add", ".")
    git("commit", "-m", "change code")
    with pytest.raises(ValueError, match="code changed"):
        bench.evidence_revision(report, tmp_path)
