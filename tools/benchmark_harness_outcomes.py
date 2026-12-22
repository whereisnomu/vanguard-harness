"""Bounded, resumable driver for the frozen harness outcomes catalogue.

Adapters receive one JSON request on stdin and must return one JSON result on
stdout. The adapter owns execution/grading; this driver records its evidence.
"""

import argparse
import hashlib
import json
import math
import os
import shlex
import stat
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def _expected_live_label(kind, manifest_case):
    if kind == "ui":
        return "live_browser"
    if kind == "application" and manifest_case.get("requires_live_native_ui") is True:
        return "live_native_ui"
    return "live_model"


_USAGE = {"prompt_tokens": None, "completion_tokens": None, "total_tokens": None,
          "cost_usd": None, "coverage": "unknown"}


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _file_hash(path):
    return _sha256(path.read_bytes())


def _is_link_or_reparse(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


def _tree_hash(root):
    root = Path(root)
    if _is_link_or_reparse(root):
        raise ValueError(f"fixture root is a link: {root}")
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError(f"fixture root is not a directory: {root}")
    entries = []
    # Match the frozen Windows ordering on every platform.
    paths = sorted(root.rglob("*"), key=lambda path: tuple(
        part.casefold() for part in path.relative_to(root).parts))
    seen = set()
    for path in paths:
        name = path.relative_to(root).as_posix().casefold()
        if name in seen:
            raise ValueError(f"fixture contains case-colliding paths: {path}")
        seen.add(name)
        if _is_link_or_reparse(path):
            raise ValueError(f"fixture contains a link: {path}")
        # Python may create bytecode caches while running an oracle.
        if "__pycache__" in path.relative_to(root).parts:
            continue
        if path.is_file():
            entries.append([path.relative_to(root).as_posix(), _file_hash(path)])
    return _sha256(json.dumps(entries, separators=(",", ":")).encode())


def _read_inputs(seed_path, scenarios_path):
    seed_path = Path(seed_path)
    scenarios_path = Path(scenarios_path)
    if _is_link_or_reparse(seed_path) or _is_link_or_reparse(scenarios_path):
        raise ValueError("benchmark seed and catalogue may not be links")
    seed_path = seed_path.resolve(strict=True)
    scenarios_path = scenarios_path.resolve(strict=True)
    seed = json.loads(seed_path.read_text(encoding="utf-8"))
    catalogue = scenarios_path.read_bytes()
    if seed.get("version") != 1 or seed.get("catalogue_sha256") != _sha256(catalogue):
        raise ValueError("frozen catalogue hash does not match the benchmark seed")
    scenarios = json.loads(catalogue)
    cases = scenarios.get("cases")
    if not isinstance(cases, list) or len(cases) != 12:
        raise ValueError("benchmark requires exactly the frozen 12-case catalogue")
    roots, oracle_files, manifests = {}, {}, {}

    def resolve_seed_path(value):
        if not isinstance(value, str) or not value:
            raise ValueError("seed fixture and oracle paths must be relative to the seed file")
        candidate = Path(value)
        if (candidate.is_absolute()
                or ".." in candidate.parts or candidate.drive):
            raise ValueError("seed fixture and oracle paths must be relative to the seed file")
        path = seed_path.parent / candidate
        current = seed_path.parent
        for part in candidate.parts:
            current = current / part
            if _is_link_or_reparse(current):
                raise ValueError("seed fixture and oracle paths may not cross symlinks")
        return path.resolve(strict=True)

    fixture_pins = seed.get("fixture_sha256_by_kind")
    oracle_pins = seed.get("oracle_sha256_by_kind")
    if not isinstance(fixture_pins, dict) or not isinstance(oracle_pins, dict):
        raise ValueError("benchmark seed must pin each fixture tree and oracle file hash")
    for kind in ("software", "ui", "application"):
        roots[kind] = resolve_seed_path(seed["fixture_roots"][kind])
        oracle_files[kind] = resolve_seed_path(seed["oracle_roots"][kind])
        if _tree_hash(roots[kind]) != fixture_pins.get(kind):
            raise ValueError(f"frozen fixture hash does not match the benchmark seed: {kind}")
        if _file_hash(oracle_files[kind]) != oracle_pins.get(kind):
            raise ValueError(f"frozen oracle hash does not match the benchmark seed: {kind}")
        if not oracle_files[kind].is_file():
            raise ValueError(f"controller oracle is missing: {kind}")
        manifest_path = roots[kind] / "manifest.json"
        manifests[kind] = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifests[kind].get("label") != "offline_fixture":
            raise ValueError(f"{kind} fixture manifest has an unexpected label")
    return seed, scenarios, roots, oracle_files, manifests


def _load_existing(output):
    if not output.exists():
        return []
    rows = []
    for line_number, line in enumerate(output.read_text(encoding="utf-8").splitlines(), 1):
        try:
            row = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"existing result file is invalid at line {line_number}") from error
        if not isinstance(row, dict):
            raise ValueError(f"existing result is not an object at line {line_number}")
        rows.append(row)
    return rows


def _identity(row):
    versions = json.dumps(row.get("versions", {}), sort_keys=True, separators=(",", ":"))
    return (row.get("case"), row.get("variant"), row.get("repeat"), row.get("label"),
            row.get("fixture_hash"), row.get("oracle_hash"), row.get("catalogue_hash"),
            row.get("environment_hash"), row.get("adapter_hash"), row.get("profile"),
            row.get("workers"), row.get("model"), row.get("harness_hash"), versions)


def _verified_adapter_hash(command):
    if not isinstance(command, list) or not command or any(not isinstance(part, str) for part in command):
        raise ValueError("adapter command must be a non-empty argv array")
    executable = Path(command[0]).expanduser()
    if not executable.is_absolute() or _is_link_or_reparse(executable) or not executable.is_file():
        raise ValueError("adapter must start with an explicit local regular executable path")
    cwd = Path.cwd().resolve()
    files = []
    for index, argument in enumerate(command[1:], 1):
        candidate = Path(argument).expanduser()
        candidate = candidate if candidate.is_absolute() else cwd / candidate
        if candidate.exists() and _is_link_or_reparse(candidate):
            raise ValueError("adapter command files may not be symlinks")
        if candidate.is_file():
            files.append({"argv_index": index, "path": str(candidate.resolve()),
                          "sha256": _file_hash(candidate)})
    identity = {
        "cwd": str(cwd),
        "argv": command,
        "executable": {"path": str(executable.resolve()), "sha256": _file_hash(executable)},
        "file_arguments": files,
    }
    return _sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode())


def _run_adapter(command, request):
    completed = subprocess.run(command, input=json.dumps(request, sort_keys=True), text=True,
                               capture_output=True, check=False)
    if completed.returncode:
        raise RuntimeError(f"adapter failed with exit {completed.returncode}")
    try:
        result = json.loads(completed.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError("adapter returned invalid JSON") from error
    if (not isinstance(result, dict) or result.get("status") not in ("accepted", "rejected", "failed")
            or result.get("label") != request["label"]
            or not isinstance(result.get("result_ref"), str) or not result["result_ref"]
            or len(result["result_ref"]) > 512):
        raise RuntimeError("adapter result requires observed status, matching label and evidence reference")
    attempts, retries = result.get("attempts"), result.get("retries")
    if type(attempts) is not int or attempts < 1:
        raise RuntimeError("adapter result requires attempts >= 1")
    if type(retries) is not int or retries < 0 or retries >= attempts:
        raise RuntimeError("adapter result requires retries from 0 to attempts - 1")
    latency = result.get("latency_seconds")
    if type(latency) not in (int, float) or not math.isfinite(latency) or latency < 0:
        raise RuntimeError("adapter result requires finite non-negative latency_seconds")
    observed = {"status": result["status"], "attempts": attempts, "retries": retries,
                "latency_seconds": latency}
    result_ref = result.get("result_ref")
    if isinstance(result_ref, str) and len(result_ref) <= 512:
        observed["result_ref"] = result_ref
    correction = result.get("human_correction_minutes")
    if correction is not None and (type(correction) not in (int, float)
                                   or not math.isfinite(correction) or correction < 0):
        raise RuntimeError("adapter human_correction_minutes must be null or finite and non-negative")
    if correction is not None:
        observed["human_correction_minutes"] = correction
    usage = result.get("usage")
    if usage is not None and not isinstance(usage, dict):
        raise RuntimeError("adapter usage must be an object or null")
    if isinstance(usage, dict):
        observed_usage = {}
        for field in ("prompt_tokens", "completion_tokens", "total_tokens"):
            value = usage.get(field)
            if value is not None and (type(value) is not int or value < 0):
                raise RuntimeError(f"adapter usage.{field} must be null or a non-negative integer")
            if value is not None:
                observed_usage[field] = value
        cost = usage.get("cost_usd")
        if cost is not None and (type(cost) not in (int, float)
                                 or not math.isfinite(cost) or cost < 0):
            raise RuntimeError("adapter usage.cost_usd must be null or finite and non-negative")
        if cost is not None:
            observed_usage["cost_usd"] = cost
        coverage = usage.get("coverage", "unknown")
        if coverage not in ("complete", "partial", "unknown"):
            raise RuntimeError("adapter usage.coverage must be complete, partial or unknown")
        if (coverage == "complete"
                and any(field not in observed_usage for field in (
                    "prompt_tokens", "completion_tokens", "total_tokens"))):
            raise RuntimeError("adapter complete usage requires all token counters")
        observed_usage["coverage"] = coverage
        observed["usage"] = observed_usage
    return observed


def _append(output, row):
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def _adapter_arg(value):
    try:
        command = json.loads(value)
    except json.JSONDecodeError:
        command = shlex.split(value, posix=os.name != "nt")
    if not isinstance(command, list) or not command or not all(isinstance(part, str) for part in command):
        raise argparse.ArgumentTypeError("adapter must be a JSON string array or executable command")
    return command


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("baseline", "paired", "report"))
    parser.add_argument("--seed", type=Path)
    parser.add_argument("--scenarios", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--results", type=Path, help="measured JSONL input for report mode")
    parser.add_argument("--baseline-profile")
    parser.add_argument("--candidate-profile")
    parser.add_argument("--baseline-workers", type=int, choices=(1, 2), default=1)
    parser.add_argument("--candidate-workers", type=int, choices=(1, 2), default=2)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=1)
    parser.add_argument("--live", action="store_true", help="execute a configured adapter")
    parser.add_argument("--baseline-adapter", type=_adapter_arg)
    parser.add_argument("--candidate-adapter", type=_adapter_arg)
    parser.add_argument("--baseline-root", type=Path, help="frozen original harness checkout")
    parser.add_argument("--candidate-root", type=Path, help="candidate harness checkout")
    parser.add_argument("--profile")
    parser.add_argument("--model")
    parser.add_argument("--versions", help="JSON object of adapter/toolchain versions")
    parser.add_argument("--environment", type=Path, help="JSON fingerprint shared by both variants")
    args = parser.parse_args(argv)
    try:
        if args.mode == "report":
            from vanguard.scorecard import build_profile_comparison
            from vanguard.scenario_catalog import scenario_class
            if (not args.results or not args.baseline_profile or not args.candidate_profile
                    or not args.seed or not args.scenarios):
                raise ValueError("report mode requires results, frozen seed, scenarios and both profiles")
            seed, scenarios, fixture_roots, oracle_files, manifests = _read_inputs(args.seed, args.scenarios)
            fixture_hashes = {kind: _tree_hash(root) for kind, root in fixture_roots.items()}
            oracle_hashes = {kind: _file_hash(path) for kind, path in oracle_files.items()}
            expected_labels = {}
            for case in scenarios["cases"]:
                kind = scenario_class(case["id"])
                manifest_case = next((item for item in manifests[kind].get("cases", [])
                                      if item.get("case") == case["id"]), None)
                if manifest_case is None:
                    raise ValueError(f"fixture manifest does not describe {case['id']}")
                expected_labels[case["id"]] = _expected_live_label(kind, manifest_case)
            rows = _load_existing(args.results)
            report = build_profile_comparison(rows, baseline_profile=args.baseline_profile,
                                              candidate_profile=args.candidate_profile,
                                              baseline_workers=args.baseline_workers,
                                              candidate_workers=args.candidate_workers,
                                              expected_cases=[case["id"] for case in scenarios["cases"]],
                                              expected_labels=expected_labels,
                                              expected_inputs={"catalogue_hash": seed["catalogue_sha256"],
                                                               "fixture_hashes": fixture_hashes,
                                                               "oracle_hashes": oracle_hashes})
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n",
                                   encoding="utf-8")
            print(json.dumps({"status": report["status"], "matched_scenarios": report["matched_scenarios"],
                              "output": str(args.output)}, sort_keys=True))
            return 0 if report["status"] == "complete" else 2
        if not args.seed or not args.scenarios:
            raise ValueError("benchmark mode requires --seed and --scenarios")
        seed, scenarios, fixture_roots, oracle_files, manifests = _read_inputs(args.seed, args.scenarios)
        output = args.output.resolve()
        existing = _load_existing(output)
        seen = {_identity(row) for row in existing if args.live and row.get("status") != "planned"}
        if args.live:
            if not args.model or not args.versions:
                raise ValueError("live backend requires explicit --model and --versions")
            if args.mode == "baseline" and not (args.baseline_profile or args.profile):
                raise ValueError("live baseline requires explicit --baseline-profile")
            if args.mode == "paired" and not (args.baseline_profile and args.candidate_profile):
                raise ValueError("live paired mode requires explicit --baseline-profile and --candidate-profile")
            if args.mode == "baseline" and not args.baseline_adapter:
                raise ValueError("live baseline backend adapter is required")
            if args.mode == "paired" and not (args.baseline_adapter and args.candidate_adapter):
                raise ValueError("live paired mode requires both baseline and candidate backend adapters")
            if not args.baseline_root or (args.mode == "paired" and not args.candidate_root):
                raise ValueError("live mode requires explicit baseline and candidate harness roots")
            versions = json.loads(args.versions)
            if not isinstance(versions, dict) or not versions:
                raise ValueError("--versions must be a non-empty JSON object")
            adapter_hashes = {
                "baseline": _verified_adapter_hash(args.baseline_adapter),
                **({"candidate": _verified_adapter_hash(args.candidate_adapter)}
                   if args.mode == "paired" else {}),
            }
        else:
            versions = {}
            adapter_hashes = {}
        harness_roots = {}
        if args.live:
            harness_roots["baseline"] = args.baseline_root.resolve(strict=True)
            harness_hashes = {"baseline": _tree_hash(harness_roots["baseline"])}
            if args.mode == "paired":
                harness_roots["candidate"] = args.candidate_root.resolve(strict=True)
                harness_hashes["candidate"] = _tree_hash(harness_roots["candidate"])
        else:
            harness_hashes = {}
        environment = {}
        if args.environment:
            environment_bytes = args.environment.read_bytes()
            environment = json.loads(environment_bytes)
            if not isinstance(environment, dict):
                raise ValueError("environment fingerprint must be a JSON object")
            environment_hash = _sha256(environment_bytes)
        else:
            environment_hash = None
        if args.live and environment_hash is None:
            raise ValueError("live benchmark requires a shared --environment fingerprint")
        from vanguard.scenario_catalog import scenario_class

        fixture_hashes = {kind: _tree_hash(root) for kind, root in fixture_roots.items()}
        oracle_hashes = {kind: _file_hash(path) for kind, path in oracle_files.items()}
        jobs = []
        for case in scenarios["cases"]:
            kind = scenario_class(case["id"])
            if kind is None:
                raise ValueError(f"unknown scenario class for {case['id']}")
            manifest_case = next((item for item in manifests[kind].get("cases", [])
                                  if item.get("case") == case["id"]), None)
            if manifest_case is None:
                raise ValueError(f"fixture manifest does not describe {case['id']}")
            variants = (("baseline", args.baseline_adapter),) if args.mode == "baseline" else (
                ("baseline", args.baseline_adapter), ("candidate", args.candidate_adapter),
            )
            repeats = (1,) if args.mode == "baseline" else (1, 2, 3)
            for variant, adapter in variants:
                for repeat in repeats:
                    jobs.append((case, kind, manifest_case, variant, repeat, adapter))
        for case, kind, manifest_case, variant, repeat, adapter in jobs:
            required_native = manifest_case.get("requires_live_native_ui") is True
            expected_live_label = _expected_live_label(kind, manifest_case)
            label = expected_live_label if args.live else "offline_fixture"
            base = {
                "case": case["id"], "variant": variant, "repeat": repeat, "label": label,
                "expected_live_label": expected_live_label,
                "fixture_hash": fixture_hashes[kind], "oracle_hash": oracle_hashes[kind],
                "catalogue_hash": seed["catalogue_sha256"], "environment_hash": environment_hash,
                "adapter_hash": adapter_hashes.get(variant),
                "harness_hash": harness_hashes.get(variant),
                "profile": ((args.baseline_profile or args.profile) if variant == "baseline"
                            else args.candidate_profile) if args.live else None,
                "workers": args.workers if args.live else None,
                "model": args.model if args.live else None,
                "human_correction_minutes": None,
                "versions": versions, "usage": dict(_USAGE),
            }
            key = _identity(base)
            if key in seen:
                continue
            if not args.live:
                _append(output, {**base, "status": "planned"})
                seen.add(key)
                continue
            request = {
                **base, "task_prompt": case["task_prompt"], "seed_contract": case["seed_contract"],
                "workers": args.workers,
                "oracle_ids": case["required_controller_oracles"],
                "fixture_manifest_case": manifest_case,
                "required_observations": ("live_native_ui",) if required_native else (),
                "fixture_root": str(fixture_roots[kind]), "oracle": str(oracle_files[kind]),
                "harness_root": str(harness_roots[variant]),
                "environment": environment,
            }
            result = _run_adapter(adapter, request)
            row = {**base, **result}
            row["accepted"] = result["status"] == "accepted"
            row["attempts"] = result["attempts"]
            row["retries"] = result["retries"]
            row["usage"] = {**_USAGE, **result.get("usage", {})}
            _append(output, row)
            seen.add(key)
        print(json.dumps({"status": "complete", "mode": args.mode, "live": args.live,
                          "planned_or_observed": len(jobs), "output": str(output)}, sort_keys=True))
        return 0
    except (OSError, KeyError, ValueError, RuntimeError, json.JSONDecodeError, StopIteration) as error:
        print(f"benchmark blocked: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
