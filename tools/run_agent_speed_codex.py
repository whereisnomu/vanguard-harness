"""Run isolated, resumable Codex comparisons using each revision's controller.

This command explicitly starts paid/quota-consuming Codex sessions. It never uses
the local model backend. Keep the output directory outside both controller trees.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

CASES = ("feature", "independent", "chain")
RISK = {"risk": "low", "human_gate_required": False}
FULL = ["{python}", "-m", "pytest", "-q"]
LINT = ["{python}", "-m", "ruff", "check", "src", "tests"]


def command(code):
    return ["{python}", "-c", code]


def scenario(name):
    feature = ["src/queue_ops.py", "tests/test_queue_ops.py", "README.md"]
    definitions = {
        "feature": [
            ("filter", feature, "Implement select_jobs(jobs, minimum) in src/queue_ops.py. "
             "Keep jobs whose priority is at least minimum, preserving order.",
             "from src.queue_ops import select_jobs; assert select_jobs([{'priority': 2}], 2) == [{'priority': 2}]"),
            ("cli", feature, "Add a CLI to src/queue_ops.py. python -m src.queue_ops takes a JSON "
             "jobs list and an integer minimum as positional arguments, and prints JSON.",
             "import subprocess,sys,json; assert json.loads(subprocess.check_output([sys.executable,'-m','src.queue_ops','[]','2'])) == []"),
            ("tests", feature, "Add pytest tests for select_jobs and its CLI in tests/test_queue_ops.py. "
             "Document usage and select_jobs in README.md.",
             "from pathlib import Path; assert 'select_jobs' in Path('README.md').read_text(encoding='utf8')"),
        ],
        "independent": [
            ("queue", ["src/queue_ops.py", "tests/test_queue_ops.py"],
             "Implement queue_length(items) returning the number of items. Add pytest tests.",
             "from src.queue_ops import queue_length; assert queue_length([1,2]) == 2"),
            ("ledger", ["src/ledger_ops.py", "tests/test_ledger_ops.py"],
             "Implement ledger_total(entries) returning the sum of integer entries. Add pytest tests.",
             "from src.ledger_ops import ledger_total; assert ledger_total([2,-1]) == 1"),
        ],
        "chain": [
            ("schema", ["src/schema_ops.py", "tests/test_schema_ops.py"],
             "Implement validate_record(record) returning a dict with a stripped nonempty string id. "
             "Raise ValueError for an invalid id. Add pytest tests.",
             "from src.schema_ops import validate_record; assert validate_record({'id':' a '}) == {'id':'a'}"),
            ("reader", ["src/reader_ops.py", "tests/test_reader_ops.py"],
             "Implement read_records(path) reading JSON lines and validating each with src.schema_ops.validate_record. "
             "Return a list and add pytest tests.",
             "from src.reader_ops import read_records; assert callable(read_records)"),
            ("report", ["src/report_ops.py", "tests/test_report_ops.py"],
             "Implement summarize(path) using src.reader_ops.read_records. Return a sorted list of ids. "
             "Add pytest tests.",
             "from src.report_ops import summarize; assert callable(summarize)"),
        ],
    }[name]
    tasks = []
    for key, paths, prompt, check in definitions:
        task = dict(id=key, title=key, prompt=prompt, paths=paths,
                    depends_on=[tasks[-1]["id"]] if tasks and name != "independent" else [],
                    checks=[command(check)], risk_review=RISK.copy(),
                    classification=dict(intent="implement", domain=name, rationale=key,
                                        confidence=0.9, tools=[], unavailable=[]))
        if name == "feature":
            task["small_feature"] = "queue-filter"
        tasks.append(task)
    return dict(version=1, name=name, spec="Implement the " + name + " benchmark scenario.",
                tasks=tasks, integration_checks=[FULL, LINT], risk_review=RISK.copy())


def usage(outputs):
    turns = []
    calls = 0
    complete = True
    for output in outputs:
        found = False
        for line in output.splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(event, dict):
                continue
            if event.get("type") == "turn.completed" and isinstance(event.get("usage"), dict):
                turns.append(event["usage"])
                found = True
            if event.get("type") == "item.completed" and event.get("item", {}).get("type") in (
                    "command_execution", "file_change", "mcp_tool_call", "web_search"):
                calls += 1
        complete = complete and found
    totals = {}
    for key in ("input_tokens", "cached_input_tokens", "output_tokens"):
        values = [turn.get(key) for turn in turns]
        totals[key] = sum(values) if complete and values and all(type(v) is int and v >= 0 for v in values) else None
    return dict(totals, tool_calls=calls if complete and turns else None)


def git_fixture(repo, evidence, *args):
    def snapshot():
        return {key: subprocess.run(["git", "-C", str(repo), *argv], capture_output=True,
                                    text=True).stdout.strip() for key, argv in {
            "head": ["rev-parse", "--verify", "HEAD"], "status": ["status", "--porcelain=v2", "--branch"]
        }.items()}
    before = snapshot()
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    after = snapshot()
    with evidence.open("a", encoding="utf8") as file:
        file.write(json.dumps(dict(args=args, before=before, after=after, code=result.returncode)) + "\n")
    result.check_returncode()


def fixture(repo, name, evidence):
    repo.mkdir(parents=True)
    plan = scenario(name)
    files = {path for task in plan["tasks"] for path in task["paths"]}
    for path in sorted(files):
        dest = repo / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text("# Benchmark fixture\n" if dest.suffix == ".py" else "# Benchmark\n", encoding="utf8")
    (repo / "ruff.toml").write_text('[lint]\nselect = ["E4", "E7", "E9", "F"]\n', encoding="utf8")
    # The independent acceptance oracle is outside the writable task paths.
    assertions = {
        "feature": "from src.queue_ops import select_jobs\nimport subprocess,sys,json\n"
                   "assert select_jobs([{'priority': 1}, {'priority': 2}], 2) == [{'priority': 2}]\n"
                   "assert json.loads(subprocess.check_output([sys.executable,'-m','src.queue_ops','[]','2'])) == []\n",
        "independent": "from src.queue_ops import queue_length\nfrom src.ledger_ops import ledger_total\n"
                       "assert queue_length([1,2]) == 2\nassert ledger_total([2,-1]) == 1\n",
        "chain": "from src.report_ops import summarize\n"
                 "def test_report(tmp_path):\n p=tmp_path/'records.jsonl'\n p.write_text('{\"id\":\" b \"}\\n{\"id\":\"a\"}\\n')\n"
                 " assert summarize(p) == ['a','b']\n",
    }[name]
    oracle = repo / "acceptance/test_contract.py"
    oracle.parent.mkdir()
    oracle.write_text("def test_contract():\n" + "".join(" " + line + "\n" for line in assertions.splitlines())
                      if name != "chain" else assertions, encoding="utf8")
    git_fixture(repo, evidence, "init", "-b", "main")
    git_fixture(repo, evidence, "add", ".")
    git_fixture(repo, evidence, "-c", "user.name=Vanguard benchmark", "-c", "user.email=benchmark@localhost",
                "-c", "core.hooksPath=", "commit", "-m", "Initialize benchmark fixture")
    return plan


def execute(root, directory, name, executable, model, timeout):
    sys.path.insert(0, str(root / "src"))
    from vanguard.agents import CodexWorker, make_plan
    from vanguard.runner import Orchestrator

    directory.mkdir(parents=True)
    repo, run = directory / "repo", directory / "run"
    draft = fixture(repo, name, directory / "fixture-git.jsonl")

    class Planner:
        def complete(self, messages):
            return {"content": json.dumps(draft)}, {}

    started = time.perf_counter()
    plan = make_plan(Planner(), draft["spec"], worker_backend="codex")
    result = Orchestrator(repo, plan, run, worker=CodexWorker(executable, model=model, timeout=timeout,
                          windows_sandbox="mxc" if os.name == "nt" else None, reasoning_effort="medium"),
                          max_workers=1, timeout=timeout).execute()
    elapsed = time.perf_counter() - started
    outputs = []
    for path in sorted((run / "evidence").glob("codex-*.json")):
        trace = json.loads(path.read_text(encoding="utf8"))
        outputs.append(trace.get("output", ""))
    checks = list(result.get("integration_checks", []))
    tasks = list(result["tasks"].values())
    for task in tasks:
        checks.extend(task.get("checks", []))
    check_seconds = sum(c.get("seconds", 0) for c in checks)
    integration = result.get("integration_checks", [])
    passed = {"pytest": len(integration) > 0 and integration[0].get("code") == 0,
              "ruff": len(integration) > 1 and integration[1].get("code") == 0}
    row = dict(source="codex", run_id=result["run_id"], seconds=elapsed, check_seconds=check_seconds,
               sessions=len(outputs), tasks=len(tasks), accepted=sum(t["status"] == "merged" for t in tasks),
               retries=max(0, len(outputs) - len(tasks)), checks=passed, **usage(outputs))
    row["complete"] = result["status"] == "complete" and all(passed.values())
    return row


def input_digest():
    # Normalize line endings so the fixture identity survives a Git checkout.
    return hashlib.sha256(Path(__file__).read_text(encoding="utf8").encode()).hexdigest()


def matrix(args):
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "tools"))
    import benchmark_agent_speed as bench

    roots = {"baseline": args.baseline_root.resolve(), "candidate": args.controller_root.resolve()}
    output = args.output.resolve()
    if any(output.is_relative_to(path) for path in roots.values()):
        raise ValueError("matrix output must be outside both controller trees")
    revisions = {label: subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"],
                 text=True).strip() for label, path in roots.items()}
    base = json.loads(bench.BASE.read_text(encoding="utf8"))
    if revisions["baseline"] != base["revision"]:
        raise ValueError("baseline revision differs from the recorded baseline")
    version = subprocess.check_output([args.codex, "--version"], text=True).strip()
    settings = dict(inputs=bench.config()["inputs"], live_inputs=input_digest(), profile="codex",
                    model=args.model, cli_version=version,
                    limits=dict(worker_timeout=args.timeout, workers=1, reasoning="medium",
                                sandbox="mxc" if os.name == "nt" else "workspace-write"))
    report = {label: dict(source="codex", revision=revision, config=settings, engine="python",
                          automatic_parallelism=False, samples={name: [] for name in CASES})
              for label, revision in revisions.items()}
    for repeat in range(5):
        for case in CASES:
            for label in (("baseline", "candidate") if repeat % 2 == 0 else ("candidate", "baseline")):
                parent = output / label
                directory = parent / f"{case}-{repeat}"
                measurement = directory / "measurement.json"
                if not measurement.is_file():
                    if directory.exists():
                        raise ValueError(f"Incomplete run preserved at {directory}; inspect it before retrying")
                    argv = [sys.executable, str(Path(__file__).resolve()), "--controller-root", str(roots[label]),
                            "--output", str(parent), "--case", case, "--repeat", str(repeat),
                            "--codex", args.codex, "--model", args.model, "--timeout", str(args.timeout)]
                    subprocess.run(argv, check=False)
                if not measurement.is_file():
                    raise ValueError(f"Missing measurement at {directory}")
                row = json.loads(measurement.read_text(encoding="utf8"))
                if (row["revision"] != revisions[label] or row["model"] != args.model
                        or row["timeout"] != args.timeout or row["case"] != case
                        or row["repeat"] != repeat or row.get("live_inputs") != input_digest()
                        or row.get("cli_version") != version or not row["complete"]):
                    raise ValueError(f"Failed or incompatible measurement at {measurement}")
                report[label]["samples"][case].append(row)
    bench.verify_codex(report, base, dict(base, revision=revisions["candidate"]))
    output.mkdir(parents=True, exist_ok=True)
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--controller-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--repeat", type=int)
    parser.add_argument("--matrix", action="store_true", help="Run or resume all 30 Codex observations")
    parser.add_argument("--baseline-root", type=Path)
    parser.add_argument("--codex", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("timeout must be positive")
    if args.matrix:
        if not args.baseline_root or args.case is not None or args.repeat is not None:
            parser.error("matrix requires --baseline-root and excludes --case and --repeat")
        try:
            return matrix(args)
        except (ValueError, KeyError) as exc:
            parser.error(str(exc))
    if args.case is None or args.repeat not in range(5):
        parser.error("repeat must be 0..4 and timeout must be positive")
    root = args.controller_root.resolve()
    directory = args.output.resolve() / f"{args.case}-{args.repeat}"
    if directory.exists() or directory.is_relative_to(root):
        parser.error("output must be new and outside the controller tree")
    revision = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    dirty = subprocess.check_output(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"], text=True)
    if dirty:
        parser.error("controller must have a clean tracked working tree")
    row = execute(root, directory, args.case, args.codex, args.model, args.timeout)
    version = subprocess.check_output([args.codex, "--version"], text=True).strip()
    row.update(revision=revision, case=args.case, repeat=args.repeat, model=args.model, cli_version=version,
               timeout=args.timeout, controller_workers=1, live_inputs=input_digest())
    (directory / "measurement.json").write_text(json.dumps(row, indent=2) + "\n", encoding="utf8")
    print(json.dumps(row))
    return 0 if row["complete"] else 1


if __name__ == "__main__":
    sys.exit(main())
