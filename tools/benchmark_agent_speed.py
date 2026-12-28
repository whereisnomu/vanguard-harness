"""Offline agent workflow measurements. Never starts a worker."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["baseline", "compare", "verify"])
    parser.add_argument("--baseline-only", action="store_true")
    parser.add_argument("--baseline", type=Path, default=BASE)
    parser.add_argument("--scenario", choices=["checks", "scheduling", "search", "context"])
    args = parser.parse_args()
    if args.scenario:
        if args.mode != "compare":
            parser.error("--scenario requires compare")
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
    print(json.dumps(current))


if __name__ == "__main__":
    main()
