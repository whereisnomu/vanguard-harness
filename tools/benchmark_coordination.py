"""Run deterministic coordination scenarios against disposable Git repositories."""

import argparse
import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

from vanguard.process import git
from vanguard.runner import Orchestrator

MANIFEST = Path(__file__).resolve().parents[1] / "benchmarks/coordination/scenarios.json"


def scenario(repo, name, workers):
    def make_task(task_id):
        path = "shared.txt" if name == "overlap" else task_id + ".txt"
        condition = f"'{task_id}' in Path('{path}').read_text()"
        if name == "semantic" and task_id == "one":
            condition += " and not Path('two.txt').exists()"
        return {"id": task_id, "title": task_id, "prompt": "Fixture change",
                "paths": [path], "depends_on": ["one"] if name == "dependency" and task_id == "two" else [],
                "checks": [["{python}", "-c", "from pathlib import Path; assert " + condition]]}

    plan = {"version": 1, "name": name, "spec": "Create and verify the fixture files.",
            "tasks": [make_task("one"), make_task("two")],
            "integration_checks": [["{python}", "-c", "pass"]]}

    def fixture_worker(task, directory, context):
        path = directory / task["paths"][0]
        if name == "overlap":
            old = path.read_text(encoding="utf-8") if path.exists() else ""
            path.write_text(old + task["id"] + "\n", encoding="utf-8")
        else:
            path.write_text(task["id"], encoding="utf-8")
        if name == "external_edit" and task["id"] == "one":
            (repo / "one.txt").write_text("external", encoding="utf-8")
        return {"summary": "deterministic fixture"}

    return plan, fixture_worker


def run_scenario(root, entry):
    repo = root / entry["name"] / "repo"
    repo.mkdir(parents=True)
    git(repo, "init", "-b", "main")
    git(repo, "-c", "user.name=Benchmark", "-c", "user.email=benchmark@localhost",
        "commit", "--allow-empty", "-m", "base")
    plan, worker = scenario(repo, entry["name"], entry["workers"])
    started = time.monotonic()
    result = Orchestrator(repo, plan, repo.parent / "run", worker=worker,
                          max_workers=entry["workers"]).execute()
    elapsed = time.monotonic() - started
    tasks = result["tasks"]
    return {"scenario": entry["name"], "workers": entry["workers"], "status": result["status"],
            "expected": entry["expected"], "passed": result["status"] == entry["expected"],
            "elapsed_seconds": round(elapsed, 3), "merged_tasks": sum(t["status"] == "merged" for t in tasks.values()),
            "additional_attempts": sum(max(0, t.get("attempt", 0) - 1) for t in tasks.values()),
            "blockers": [t["blocker_code"] for t in tasks.values() if t.get("blocker_code")]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    raw = MANIFEST.read_bytes()
    manifest = json.loads(raw)
    with tempfile.TemporaryDirectory(prefix="vanguard-coordination-") as directory:
        rows = [run_scenario(Path(directory), entry) for entry in manifest["scenarios"]]
    report = {"version": 1, "mode": "fixture-no-llm", "manifest_sha256": hashlib.sha256(raw).hexdigest(),
              "scenarios": rows, "passed": all(row["passed"] for row in rows)}
    output = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    print(output)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
