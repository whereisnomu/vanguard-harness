"""Freeze, execute and independently summarize the paired fixture protocol."""

import argparse
import hashlib
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from metrics import compare, summarize

BASELINE = "7d9e908c1015ea7c417fbebff173fd4198641b97"
SCENARIOS = ("repair", "interrupt", "user_return", "refusal", "budget", "combined")
KINDS = ("vanguard", "separate")
FILES = ("benchmark.py", "metrics.py", "probe.py", "oracle.py")
LIMITS = {"repeats": 3, "process_timeout_seconds": 180, "workers": 3}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode("utf-8")


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], stderr=subprocess.PIPE)


def environment():
    return {"platform": platform.platform(), "python": platform.python_version(),
            "implementation": platform.python_implementation(), "machine": platform.machine(),
            "git": subprocess.check_output(["git", "--version"], text=True).strip()}


def prepare(repo, candidate, output):
    repo, output = Path(repo).resolve(), Path(output).resolve()
    if output.is_relative_to(repo):
        raise ValueError("Controller output must be outside the candidate repository")
    if output.exists():
        raise ValueError("Output must be a new directory")
    revisions = {"baseline": git(repo, "rev-parse", f"{BASELINE}^{{commit}}").decode().strip(),
                 "candidate": git(repo, "rev-parse", f"{candidate}^{{commit}}").decode().strip()}
    if revisions["baseline"] != BASELINE:
        raise ValueError("Baseline revision mismatch")
    scripts = {name: (Path(__file__).parent / name).read_bytes() for name in FILES}
    archives = {name: git(repo, "archive", "--format=tar", oid, "src/vanguard")
                for name, oid in revisions.items()}
    manifest = {"protocol": 1, "backend": "fixture", "model": None, "revisions": revisions,
                "scenarios": list(SCENARIOS), "projects": list(KINDS), "limits": LIMITS,
                "environment": environment(), "scripts": {k: sha(v) for k, v in scripts.items()},
                "archives": {k: sha(v) for k, v in archives.items()},
                "criteria": {"answer": 3, "success": "complete and independent oracle passes",
                             "repair": "observed failed check followed by independent pass",
                             "cost": "unknown without billing evidence"}}
    output.mkdir(parents=True)
    controller = output / "controller"
    controller.mkdir()
    for name, data in scripts.items():
        (controller / name).write_bytes(data)
    for name, data in archives.items():
        (controller / f"{name}.tar").write_bytes(data)
    data = encode(manifest)
    (output / "manifest.json").write_bytes(data)
    (output / "manifest.sha256").write_text(sha(data) + "\n", encoding="ascii")
    return manifest


def verified(output):
    output = Path(output).resolve()
    data = (output / "manifest.json").read_bytes()
    if sha(data) != (output / "manifest.sha256").read_text(encoding="ascii").strip():
        raise ValueError("Manifest hash mismatch")
    manifest = json.loads(data)
    if ("benchmark.py" in manifest["scripts"] and
            sha(Path(__file__).read_bytes()) != manifest["scripts"]["benchmark.py"]):
        raise ValueError("Executing controller differs from frozen controller")
    for name, digest in manifest["scripts"].items():
        if sha((output / "controller" / name).read_bytes()) != digest:
            raise ValueError(f"Controller script changed: {name}")
    for name, digest in manifest["archives"].items():
        if sha((output / "controller" / f"{name}.tar").read_bytes()) != digest:
            raise ValueError(f"Source archive changed: {name}")
    return manifest, sha(data)


def planned(manifest):
    return [(variant, kind, scenario, repeat)
            for variant in ("baseline", "candidate") for kind in manifest["projects"]
            for scenario in manifest["scenarios"] for repeat in range(1, manifest["limits"]["repeats"] + 1)]


def key(item):
    return "/".join(map(str, item))


def evidence_hash(directory):
    return sha(encode({p.name: sha(p.read_bytes()) for p in sorted(directory.iterdir()) if p.is_file()}))


def candidate_issues(rows):
    issues = []
    for row in rows:
        parts = row["id"].split("/")
        if parts[0] != "candidate":
            continue
        scenario = parts[2]
        valid = row.get("evidence_present") is True and not row.get("unsupported") and not row.get("error")
        if scenario in ("repair", "interrupt", "user_return", "combined"):
            valid = valid and row.get("status") == "complete" and row.get("oracle_pass") is True
            valid = valid and row.get("corrected") is True
            if scenario == "combined":
                valid = valid and row.get("initial_status") == "paused" and row.get("saves") == 1
                valid = valid and row.get("worker_calls") == [0, 0, 0, 1]
                steps, limit = row.get("budget_steps"), row.get("budget_limit")
                valid = valid and type(steps) is int and limit == 10 and 0 < steps <= limit
            elif scenario != "repair":
                valid = valid and row.get("initial_status") == "paused" and row.get("saves") == 1
                valid = valid and row.get("worker_calls") == [0, 0, 1]
            else:
                valid = valid and row.get("worker_calls") == [0, 1] and row.get("saves") == 0
        elif scenario in ("refusal", "budget"):
            valid = valid and row.get("status") == "paused" and row.get("oracle_pass") in (None, False)
            valid = valid and row.get("worker_calls") == [0] and row.get("saves") == 0
            valid = valid and bool(row.get("next_step"))
        else:
            valid = False
        if not valid:
            issues.append(row["id"])
    return sorted(issues)


def execute(output):
    output = Path(output).resolve()
    manifest, fingerprint = verified(output)
    if environment() != manifest["environment"]:
        raise ValueError("Environment differs from frozen manifest")
    raw = output / "runs.jsonl"
    previous = [json.loads(line) for line in raw.read_text(encoding="utf-8").splitlines()] if raw.exists() else []
    done = {row["id"] for row in previous}
    expected = {key(item) for item in planned(manifest)}
    if len(done) != len(previous) or not done <= expected or any(r["manifest"] != fingerprint for r in previous):
        raise ValueError("Invalid existing observations")
    with tempfile.TemporaryDirectory(prefix="vg7-src-") as temporary:
        sources = {}
        for variant in ("baseline", "candidate"):
            destination = Path(temporary) / variant
            destination.mkdir()
            archive = (output / "controller" / f"{variant}.tar").read_bytes()
            with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
                tar.extractall(destination, filter="data")
            sources[variant] = destination / "src"

        def one(item):
            variant, kind, scenario, repeat = item
            started = time.monotonic()
            row = {"id": key(item), "variant": variant, "project": kind, "scenario": scenario,
                   "repeat": repeat, "backend": "fixture", "model": None, "cost_usd": None,
                   "manifest": fingerprint}
            with tempfile.TemporaryDirectory(prefix="vg7-run-") as temp:
                root = Path(temp)
                env = dict(os.environ, PYTHONPATH=str(sources[variant]), PYTHONDONTWRITEBYTECODE="1",
                           PYTHONUTF8="1")
                command = [sys.executable, "-B", str(output / "controller" / "probe.py"), str(root),
                           kind, scenario, str(output / "controller" / "oracle.py"), str(sources[variant])]
                try:
                    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                                            errors="replace", env=env,
                                            timeout=manifest["limits"]["process_timeout_seconds"])
                    if result.returncode:
                        raise RuntimeError(result.stderr[-2000:] or f"Exit {result.returncode}")
                    row.update(json.loads(result.stdout))
                except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
                    row.update(status="blocked", oracle_pass=None, corrected=False, repair_opportunity=False,
                               evidence_present=False, next_step="Inspect the failed probe", error=str(error)[:2000])
                row["seconds"] = time.monotonic() - started
                evidence = output / "evidence" / ("-".join(map(str, item)) + "-" + uuid.uuid4().hex)
                evidence.mkdir(parents=True, exist_ok=False)
                for relative in ("state.json", "budget.json", "events.jsonl", "evidence/answer-1.json"):
                    path = root / "run" / relative
                    if path.is_file():
                        shutil.copyfile(path, evidence / relative.replace("/", "-"))
                (evidence / "observation.json").write_bytes(encode(row))
                row["evidence"] = str(evidence.relative_to(output)).replace(os.sep, "/")
                row["evidence_sha256"] = evidence_hash(evidence)
                return row

        with ThreadPoolExecutor(max_workers=manifest["limits"]["workers"]) as pool:
            futures = [pool.submit(one, item) for item in planned(manifest) if key(item) not in done]
            with raw.open("a", encoding="utf-8") as stream:
                for future in as_completed(futures):
                    row = future.result()
                    stream.write(json.dumps(row, sort_keys=True) + "\n")
                    stream.flush()
    return report(output)


def report(output):
    output = Path(output).resolve()
    manifest, fingerprint = verified(output)
    raw = output / "runs.jsonl"
    rows = [json.loads(line) for line in raw.read_text(encoding="utf-8").splitlines()] if raw.exists() else []
    expected = {key(item) for item in planned(manifest)}
    if (len({r["id"] for r in rows}) != len(rows) or any(r["id"] not in expected or
            r["manifest"] != fingerprint for r in rows)):
        raise ValueError("Invalid observations")
    for row in rows:
        directory = (output / row["evidence"]).resolve()
        if (not directory.is_relative_to(output / "evidence") or not directory.is_dir()
                or evidence_hash(directory) != row["evidence_sha256"]):
            raise ValueError("Observation evidence changed or is missing")
        observed = json.loads((directory / "observation.json").read_bytes())
        if observed != {k: v for k, v in row.items() if k not in ("evidence", "evidence_sha256")}:
            raise ValueError("Observation differs from controller evidence")
    groups = {}
    for variant in ("baseline", "candidate"):
        for kind in manifest["projects"]:
            for scenario in manifest["scenarios"]:
                selected = [r for r in rows if (r["variant"], r["project"], r["scenario"]) ==
                            (variant, kind, scenario)]
                repeats = manifest["limits"]["repeats"]
                groups[f"{variant}/{kind}/{scenario}"] = summarize(selected, repeats, injected_defects=repeats)
    comparisons = {}
    for kind in manifest["projects"]:
        for scenario in manifest["scenarios"]:
            base = groups[f"baseline/{kind}/{scenario}"]
            candidate = groups[f"candidate/{kind}/{scenario}"]
            comparisons[f"{kind}/{scenario}"] = compare(base, candidate)
    complete = len(rows) == len(expected) and all(
        r.get("evidence_present") and not r.get("error") for r in rows)
    issues = candidate_issues(rows)
    regressions = []
    for kind in manifest["projects"]:
        for scenario in manifest["scenarios"]:
            base = groups[f"baseline/{kind}/{scenario}"]
            candidate = groups[f"candidate/{kind}/{scenario}"]
            if (candidate["autonomous"]["count"] < base["autonomous"]["count"]
                    or candidate["confirmed_repairs"]["count"] < base["confirmed_repairs"]["count"]
                    or candidate["false_success"]["count"] or candidate["unverified_success"]):
                regressions.append(f"{kind}/{scenario}")
    result = {"manifest": fingerprint, "backend": manifest["backend"], "model": manifest["model"],
              "expected": len(expected), "observed": len(rows), "groups": groups,
              "candidate_minus_baseline": comparisons,
              "protocol_complete": complete, "live_acceptance": "not_run",
              "baseline_unsupported": sorted(r["id"] for r in rows
                                             if r["variant"] == "baseline" and r.get("unsupported")),
              "candidate_issues": issues, "quality_regressions": regressions,
              "fixture_acceptance_complete": complete and not issues and not regressions,
              "acceptance_complete": False}
    (output / "report.json").write_bytes(encode(result))
    return result


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("prepare")
    init.add_argument("--repo", required=True)
    init.add_argument("--candidate", required=True)
    init.add_argument("--output", required=True)
    for name in ("run", "report"):
        commands.add_parser(name).add_argument("--output", required=True)
    args = parser.parse_args()
    if args.command == "prepare":
        result = prepare(args.repo, args.candidate, args.output)
        print(json.dumps({"revisions": result["revisions"], "frozen": True}))
    else:
        result = execute(args.output) if args.command == "run" else report(args.output)
        print(json.dumps({k: result[k] for k in
                          ("expected", "observed", "fixture_acceptance_complete", "acceptance_complete")}))


if __name__ == "__main__":
    main()
