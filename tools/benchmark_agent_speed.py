"""Offline agent workflow measurements. Never starts a worker."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
import platform
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vanguard.agents import make_plan  # noqa: E402
from vanguard.code_search import search_code  # noqa: E402
from vanguard.sessions import Session  # noqa: E402
from vanguard.xml_context import planner_xml  # noqa: E402

DATA = ROOT / "benchmarks/agent-speed"
INPUT = DATA / "scenarios.json"
BASE = DATA / "baseline.json"
MISSING = dict.fromkeys("sessions input_tokens cached_input_tokens output_tokens tool_calls retries accepted".split())


def config():
    return dict(version=1, backend="codex", source="fixture", python=platform.python_version(),
                platform=sys.platform, repeats=5, engine="python",
                inputs=hashlib.sha256(INPUT.read_text(encoding="utf8").encode()).hexdigest())


def proposal(name, steps):
    risk = dict(risk="low", human_gate_required=False)
    tasks = []
    for key, title, feature in steps:
        tasks.append(dict(id=key, title=title, prompt=title, small_feature=feature,
                          paths=[feature + "/", "tests/" + feature + "/"],
                          depends_on=[tasks[-1]["id"]] if tasks and name != "independent" else [],
                          checks=[["verify", key]], risk_review=risk,
                          classification=dict(intent="implement", domain=feature, rationale=title,
                                              confidence=0.9, tools=[], unavailable=[])))
    return dict(version=1, name=name, spec="Implement queue and ledger operations", tasks=tasks,
                integration_checks=[["verify", "all"]], risk_review=risk)


def observe(name, steps):
    draft = proposal(name, steps)

    class Planner:
        def complete(self, messages):
            return {"content": json.dumps(draft)}, {}

    start = time.perf_counter()
    plan = make_plan(Planner(), draft["spec"], worker_backend="codex")
    result = search_code(DATA, ["scenarios.json"], "queue", private=lambda _: False, engine="python")
    if not result["complete"] or not result["matches"]:
        raise ValueError("search failed")
    size = sum(len(planner_xml({"request": draft["spec"], "results": result}).encode())
               for _ in range(2))
    before = time.perf_counter()
    subprocess.run([sys.executable, "-m", "json.tool", str(INPUT)], check=True,
                   stdout=subprocess.DEVNULL)
    end = time.perf_counter()
    return dict(MISSING, seconds=end-start, check_seconds=end-before, check_passed=True,
                tasks=len(plan["tasks"]), planned_sessions=len(plan["tasks"]), context_bytes=size,
                checks=sum(len(t["checks"]) for t in plan["tasks"]) + len(plan["integration_checks"]))


def summarize(rows):
    return {key: dict(median=statistics.median(values), spread=max(values)-min(values))
            for key in ("seconds", "check_seconds", "planned_sessions", "context_bytes")
            for values in [[row[key] for row in rows]]}


def measure():
    settings = config()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    samples = {}
    for name, steps in json.loads(INPUT.read_text()).items():
        rows = [observe(name, steps) for _ in range(settings["repeats"])]
        samples[name] = dict(rows=rows, summary=summarize(rows))
    return dict(config=settings, revision=revision, samples=samples)


def verify(data):
    if not re.fullmatch("[a-f0-9]{40}", data.get("revision", "")):
        raise ValueError("invalid revision")
    settings = data["config"]
    expected = config()
    for key in ("python", "platform"):
        expected[key] = settings[key]
    cases = json.loads(INPUT.read_text())
    if settings != expected or data["samples"].keys() != cases.keys():
        raise ValueError("incompatible scenarios")
    for name, sample in data["samples"].items():
        rows = sample["rows"]
        if len(rows) != settings["repeats"] or sample["summary"] != summarize(rows):
            raise ValueError("invalid observations")
        for row in rows:
            if any(row[key] is not None for key in MISSING):
                raise ValueError("fixture cannot report live Codex metrics")
            if (any(type(row[k]) is not int for k in ("checks", "tasks", "planned_sessions", "context_bytes"))
                    or not math.isfinite(row["seconds"])
                    or not 0 < row["check_seconds"] <= row["seconds"] or row["check_passed"] is not True
                    or row["checks"] != len(cases[name])+1 or row["context_bytes"] <= 0
                    or not 1 <= row["tasks"] == row["planned_sessions"] <= len(cases[name])):
                raise ValueError("invalid measurement")


def compare_controller(scenario):
    if scenario == "scheduling":
        return compare_scheduling()
    from vanguard.runner import compatible
    from vanguard.test_selection import select_tests

    suite = ["tests/test_agent_speed_planning.py", "tests/test_contracts.py"]
    tasks = [{"paths": [path]} for path in suite]
    samples = {}
    names = ("full", "selected") if scenario == "checks" else ("serial", "parallel")
    for name in names:
        samples[name] = {"rows": []}

    def run(paths, ready):
        start = time.perf_counter()
        subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *paths],
                       cwd=ROOT, stdout=subprocess.PIPE, check=True)
        return start - ready, time.perf_counter() - start

    for repeat in range(config()["repeats"]):
        for name in names[::1 if repeat % 2 == 0 else -1]:
            ready = time.perf_counter()
            width = 2 if name == "parallel" and compatible(tasks[1], tasks[:1]) else 1
            if scenario == "checks":
                targets, _ = select_tests(ROOT, suite[:1], {}) if name == "selected" else ([], None)
                batches = [targets or suite]
            else:
                batches = [[path] for path in suite]
            with ThreadPoolExecutor(max_workers=width) as pool:
                futures = [pool.submit(run, batch, ready) for batch in batches]
                timings = [future.result() for future in futures]
            if scenario == "checks":
                timings.append(run(suite, time.perf_counter()))
            samples[name]["rows"].append(dict(
                MISSING, seconds=time.perf_counter() - ready, wait_seconds=sum(t[0] for t in timings),
                check_seconds=sum(t[1] for t in timings), fixture_sessions=len(batches),
                fixture_accepted=len(batches), tasks=len(batches), checks=len(timings), check_passed=True,
                batches=batches))
    for sample in samples.values():
        sample["summary"] = {
            key: dict(median=statistics.median(values), spread=max(values)-min(values))
            for key in ("seconds", "wait_seconds", "check_seconds")
            for values in [[row[key] for row in sample["rows"]]]}
    return dict(scenario=scenario, source="offline_pytest_fixture", repeats=config()["repeats"],
                python=platform.python_version(), platform=sys.platform, suite=suite, samples=samples,
                revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip())


def compare_scheduling(repeats=5):
    """Measure the real scheduler and Git integration with deterministic workers."""
    from vanguard.agents import make_plan
    from vanguard.runner import Orchestrator

    sys.path.insert(0, str(ROOT))
    from tools import run_agent_speed_codex as fixture

    samples = {name: {"rows": []} for name in ("serial", "parallel")}

    def worker(task, directory, context):
        key = task["id"]
        body = ("def queue_length(items):\n    return len(items)\n" if key == "queue" else
                "def ledger_total(entries):\n    return sum(entries)\n")
        (directory / f"src/{key}_ops.py").write_text(body, encoding="utf8")
        (directory / f"tests/test_{key}_ops.py").write_text("# Fixture test\n", encoding="utf8")
        return {"summary": "Deterministic fixture worker"}

    for repeat in range(repeats):
        for label in (("serial", "parallel") if repeat % 2 == 0 else ("parallel", "serial")):
            with tempfile.TemporaryDirectory(prefix="vanguard-schedule-") as temporary:
                root = Path(temporary)
                draft = fixture.fixture(root / "repo", "independent", root / "git.jsonl")

                class Planner:
                    def complete(self, messages):
                        return {"content": json.dumps(draft)}, {}

                start = time.perf_counter()
                plan = make_plan(Planner(), draft["spec"], worker_backend="codex")
                result = Orchestrator(root / "repo", plan, root / "run", worker,
                                      max_workers=1 if label == "serial" else 2,
                                      worker_routes={"implementer": {"backend": "codex"}}).execute()
                elapsed = time.perf_counter() - start
                if result["status"] != "complete":
                    raise ValueError("scheduler fixture did not pass integration")
                checks = list(result["integration_checks"])
                tasks = list(result["tasks"].values())
                for task in tasks:
                    checks.extend(task["checks"])
                if any(c["code"] != 0 for c in checks):
                    raise ValueError("scheduler fixture check failed")
                samples[label]["rows"].append(dict(MISSING, seconds=elapsed,
                    check_seconds=sum(c.get("seconds", 0) for c in checks),
                    fixture_sessions=len(tasks), fixture_accepted=sum(t["status"] == "merged" for t in tasks),
                    tasks=len(tasks), checks=len(checks), check_passed=True))
    for sample in samples.values():
        sample["summary"] = {
            key: dict(median=statistics.median(values), spread=max(values)-min(values))
            for key in ("seconds", "check_seconds")
            for values in [[row[key] for row in sample["rows"]]]}
    return dict(scenario="scheduling", source="deterministic_worker", repeats=repeats,
                python=platform.python_version(), platform=sys.platform, samples=samples,
                revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip())


def search_input(engine="python", query="queue", **options):
    return search_code(DATA, ["scenarios.json"], query, private=lambda _: False,
                       engine=engine, **options)


def compare_reads(scenario):
    rows = []
    for _ in range(config()["repeats"]):
        with tempfile.TemporaryDirectory() as run:
            session = Session({"id": "fixture"}, DATA, {"spec": "queue", "run_dir": run}, [])
            start = time.perf_counter()
            original = search_input()
            baseline_seconds = time.perf_counter() - start
            start = time.perf_counter()
            if scenario == "search":
                result = search_input(mode="range", query="2-3", path="scenarios.json")
                expected = [(m["line"], m["context"][m["line"] - m["context_start"]])
                            for m in original["matches"]]
                complete = result["complete"] and expected == [
                    (m["line"] + i, line) for m in result["matches"] for i, line in enumerate(m["context"])]
                full = len(json.dumps(original).encode())
                sent = len(json.dumps(result).encode())
                calls = 1
            else:
                calls = 3
                for i in range(calls):
                    result = search_input()
                    session.finish_tool({"id": str(i), "function": {"name": "search_code"}},
                                        result, args={"query": "queue"})
                saved = json.loads(session.path.read_text(encoding="utf8"))
                sent = sum(len(m["content"].encode()) for m in saved["messages"])
                full = calls * len(json.dumps(original).encode())
                complete = all(e["result"] == original for e in saved["events"])
                baseline_seconds = None  # full payload size only, no historical session timing
            if not complete or not original["complete"] or not original["matches"] or sent >= full:
                raise ValueError("Incomplete or unreduced fixture response")
            rows.append(dict(MISSING, seconds=time.perf_counter()-start, baseline_seconds=baseline_seconds,
                             full_bytes=full, context_bytes=sent, complete=complete,
                             tool_calls=calls, reads=calls*result["files"]))
    elapsed = [r["seconds"] for r in rows]
    return dict(scenario=scenario, config=config(), rows=rows, median_seconds=statistics.median(elapsed),
                spread_seconds=max(elapsed)-min(elapsed))


def native_trial(root, engine, **environment):
    source = root / "queue.py"
    source.write_bytes(b"def queue(x):\n    return x\n" * 100)
    env = dict(os.environ, VANGUARD_SEARCH_ENGINE=engine, **environment)
    env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    start = time.perf_counter()
    cold = json.loads(subprocess.check_output(
        [sys.executable, "-m", "vanguard", "search-code", "queue", "--path", "queue.py",
         "--mode", "signature"], cwd=root, env=env))
    times = {"cold": time.perf_counter() - start}
    if environment:
        return cold

    def read(**options):
        response = search_code(root, ["queue.py"], "queue", private=lambda _: False,
                               engine=engine, mode="signature", **options)
        return json.loads(json.dumps(response))

    read()
    start = time.perf_counter()
    warm = read()
    times["warm"] = time.perf_counter() - start
    start = time.perf_counter()
    source.write_bytes(b"\ndef queue(new): pass\n")
    update = read()
    times["update"] = time.perf_counter() - start
    if set(warm["reasons"]) - {"result_limit"} or not update["complete"]:
        raise ValueError(f"incomplete search: warm={warm['reasons']}, update={update['reasons']}")
    if not warm["matches"] or not update["matches"] or update["matches"][0]["line"] != 2:
        raise ValueError("stale search")
    source.write_bytes(b"queue\xff")
    invalid = read()
    try:
        read(path="outside.py")
    except ValueError as exc:
        boundary = str(exc)
    else:
        raise ValueError("scope violation")
    return times, (cold, warm, update, invalid, boundary)


def compare_native():
    from vanguard.native_search import rust_available

    available = rust_available()
    engines = ["python", "rust"] if available else ["python"]
    rows = []
    with tempfile.TemporaryDirectory() as directory:
        # Windows temporary paths can contain 8.3 names. Search pins canonical paths.
        root = Path(directory).resolve()
        fallback_root = root / "fallback"
        fallback_root.mkdir()
        fallback = native_trial(fallback_root, "auto", VANGUARD_SEARCH_LIBRARY=str(root / "absent"))
        for i in range(config()["repeats"]):
            trials = {}
            for engine in engines[::1 if i % 2 == 0 else -1]:
                trial_root = root / f"{i}-{engine}"
                trial_root.mkdir()
                trials[engine] = native_trial(trial_root, engine)
            reference = trials["python"][1]
            if fallback != reference[0] or any(result != reference for _, result in trials.values()):
                raise ValueError("search mismatch")
            rows.append(dict({e: t for e, (t, _) in trials.items()},
                             equivalent=True if available else None))
    summary = {}
    for engine in engines:
        summary[engine] = {}
        for phase in rows[0][engine]:
            values = [row[engine][phase] for row in rows]
            summary[engine][phase] = dict(median=statistics.median(values), spread=max(values)-min(values))
    return dict(scenario="native", source="fixture", available=available, default="python",
                fallback=True, rows=rows, summary=summary)


def verify_codex(report, base, current):
    seen = set()
    summaries = {}
    live_inputs = hashlib.sha256((ROOT / "tools/run_agent_speed_codex.py").read_text(encoding="utf8").encode()).hexdigest()
    for label, expected in (("baseline", base), ("candidate", current)):
        run = report[label]
        if (run["revision"] != expected["revision"] or run["source"] != "codex"
                or run["config"] != report["baseline"]["config"]
                or run["config"]["inputs"] != config()["inputs"]
                or run["config"].get("live_inputs") != live_inputs
                or run["config"]["profile"] != "codex" or not run["config"]["limits"]
                or not isinstance(run["config"]["limits"], dict)
                or not isinstance(run["config"]["model"], str) or not run["config"]["model"].strip()
                or not isinstance(run["config"].get("cli_version"), str) or not run["config"]["cli_version"].strip()
                or run["samples"].keys() != expected["samples"].keys()
                or run["automatic_parallelism"] is not False or run["engine"] != "python"):
            raise ValueError("incompatible Codex conditions or unsupported acceleration")
        summaries[label] = {}
        for name, rows in run["samples"].items():
            if len(rows) != config()["repeats"]:
                raise ValueError("missing repetitions")
            for index, row in enumerate(rows):
                if (row.get("complete") is not True or row.get("live_inputs") != live_inputs
                        or row.get("revision") != run["revision"] or row.get("model") != run["config"]["model"]
                        or row.get("cli_version") != run["config"]["cli_version"]
                        or row.get("timeout") != run["config"]["limits"].get("worker_timeout")
                        or row.get("controller_workers") != 1 or row.get("case") != name or row.get("repeat") != index
                        or not isinstance(row["run_id"], str) or not row["run_id"].strip()
                        or row["run_id"] in seen or row["source"] != "codex"
                        or any(type(row[k]) is not int or row[k] < 0 for k in (*MISSING, "tasks"))
                        or not row["tasks"] or row["sessions"] < row["tasks"]
                        or row["accepted"] > row["tasks"] or row["cached_input_tokens"] > row["input_tokens"]
                        or not row["input_tokens"] or not row["output_tokens"]
                        or any(type(row[k]) not in (int, float) or not math.isfinite(row[k])
                               or row[k] <= 0 for k in ("seconds", "check_seconds"))):
                    raise ValueError("invalid Codex observation")
                seen.add(row["run_id"])
                before = report["baseline"]["samples"][name][index]
                required = {"pytest", "ruff", *before["checks"], *row["checks"]}
                if any(row["checks"].get(key) is not True for key in required):
                    raise ValueError("lost mandatory check")
                if row["accepted"] * before["tasks"] < before["accepted"] * row["tasks"]:
                    raise ValueError("acceptance regression")
            summaries[label][name] = {
                key: dict(median=statistics.median(values), spread=max(values)-min(values))
                for key in (*MISSING, "tasks", "seconds", "check_seconds")
                for values in [[row[key] for row in rows]]}
    summaries["median_seconds_delta"] = {
        name: sample["seconds"]["median"] - summaries["baseline"][name]["seconds"]["median"]
        for name, sample in summaries["candidate"].items()}
    return summaries



def evidence_revision(report, root=ROOT):
    """Allow report and benchmark utility updates without changing the measured controller."""
    revision = report["candidate"]["revision"]
    if not isinstance(revision, str) or not re.fullmatch("[a-f0-9]{40}", revision):
        raise ValueError("invalid measured revision")
    def git(*args):
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    head = git("rev-parse", "HEAD")
    if head.returncode or git("merge-base", "--is-ancestor", revision, "HEAD").returncode:
        raise ValueError("measured revision is not an ancestor")
    changes = git("diff", "--name-only", revision, "HEAD")
    if changes.returncode or set(changes.stdout.splitlines()) - {
            "benchmarks/agent-speed/codex.json", "docs/agent-speed-acceptance.md",
            "tools/benchmark_agent_speed.py"}:
        raise ValueError("code changed after the measurement")
    if git("diff", "--quiet").returncode or git("diff", "--cached", "--quiet").returncode:
        raise ValueError("tracked working tree must be clean")
    return revision


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["baseline", "compare", "verify"])
    parser.add_argument("--baseline-only", action="store_true")
    parser.add_argument("--baseline", type=Path, default=BASE)
    parser.add_argument("--scenario", choices=["checks", "scheduling", "search", "context", "native", "all"])
    parser.add_argument("--require-codex", action="store_true")
    parser.add_argument("--require-native-comparison", action="store_true")
    parser.add_argument("--report", type=Path, default=DATA / "codex.json")
    args = parser.parse_args()
    if (args.require_codex or args.require_native_comparison) and (
            args.mode != "verify" or args.baseline_only):
        parser.error("strict checks require verify without --baseline-only")
    if args.scenario and args.mode != "compare":
        parser.error("--scenario requires compare")
    if args.require_codex and not args.report.is_file():
        parser.error("missing Codex evidence")
    if args.scenario and args.scenario != "all":
        if args.scenario == "native":
            print(json.dumps(compare_native()))
            return
        compare = compare_reads if args.scenario in ("search", "context") else compare_controller
        print(json.dumps(compare(args.scenario)))
        return
    if args.mode == "baseline":
        data = measure()
        verify(data)
        with args.baseline.open("x", encoding="utf8") as file:
            json.dump(data, file, indent=2)
            file.write("\n")
        return
    base = json.loads(args.baseline.read_text())
    verify(base)
    if args.mode == "verify" and args.baseline_only:
        print("baseline verified")
        return
    current = measure()
    verify(current)
    if args.mode == "verify":
        for name, count in {"feature": 1, "independent": 2, "chain": 3}.items():
            if any(row["tasks"] != count for row in current["samples"][name]["rows"]):
                raise ValueError(f"unexpected session count for {name}")
    if current["config"] != base["config"]:
        raise ValueError("different Python or platform")
    current["median_delta"] = {
        name: {key: stat["median"] - base["samples"][name]["summary"][key]["median"]
               for key, stat in sample["summary"].items()}
        for name, sample in current["samples"].items()}
    if args.scenario == "all":
        current["baseline_revision"] = base["revision"]
        current["comparisons"] = {name: compare_controller(name) for name in ("checks", "scheduling")}
        current["comparisons"].update({name: compare_reads(name) for name in ("search", "context")})
        current["comparisons"]["native"] = compare_native()
        current["codex"] = None
    if args.require_native_comparison:
        current["native"] = compare_native()
        if not current["native"]["available"]:
            parser.error("missing Rust comparison")
    if args.require_codex:
        try:
            report = json.loads(args.report.read_text(encoding="utf8"))
            measured = evidence_revision(report)
            current["codex"] = verify_codex(report, base, dict(current, revision=measured))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            parser.error(f"invalid Codex evidence: {exc}")
    print(json.dumps(current))


if __name__ == "__main__":
    main()
