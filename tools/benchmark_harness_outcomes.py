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
import subprocess
import sys
from pathlib import Path


_LABELS = ("offline_fixture", "synthetic_process", "live_browser", "live_native_ui", "live_model")
_USAGE = {"prompt_tokens": None, "completion_tokens": None, "total_tokens": None,
          "cost_usd": None, "coverage": "unknown"}


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _file_hash(path):
    return _sha256(path.read_bytes())


def _tree_hash(root):
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError(f"fixture root is not a directory: {root}")
    entries = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"fixture contains a link: {path}")
        if path.is_file():
            entries.append([path.relative_to(root).as_posix(), _file_hash(path)])
    return _sha256(json.dumps(entries, separators=(",", ":")).encode())


def _read_inputs(seed_path, scenarios_path):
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
    for kind in ("software", "ui", "application"):
        roots[kind] = Path(seed["fixture_roots"][kind]).resolve(strict=True)
        oracle_files[kind] = Path(seed["oracle_roots"][kind]).resolve(strict=True)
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
    executable = Path(command[0]).expanduser()
    if not executable.is_absolute() or executable.is_symlink() or not executable.is_file():
        raise ValueError("adapter must start with an explicit local regular executable path")
    return _file_hash(executable)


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
    observed = {"status": result["status"]}
    result_ref = result.get("result_ref")
    if isinstance(result_ref, str) and len(result_ref) <= 512:
        observed["result_ref"] = result_ref
    latency = result.get("latency_seconds")
    if type(latency) in (int, float) and math.isfinite(latency) and latency >= 0:
        observed["latency_seconds"] = latency
    for field in ("attempts", "retries"):
        value = result.get(field)
        if type(value) is int and value >= 0:
            observed[field] = value
    correction = result.get("human_correction_minutes")
    if type(correction) in (int, float) and math.isfinite(correction) and correction >= 0:
        observed["human_correction_minutes"] = correction
    usage = result.get("usage")
    if isinstance(usage, dict):
        observed_usage = {}
        for field in ("prompt_tokens", "completion_tokens", "total_tokens"):
            value = usage.get(field)
            if type(value) is int and value >= 0:
                observed_usage[field] = value
        cost = usage.get("cost_usd")
        if type(cost) in (int, float) and math.isfinite(cost) and cost >= 0:
            observed_usage["cost_usd"] = cost
        if usage.get("coverage") in ("complete", "partial", "unknown"):
            observed_usage["coverage"] = usage["coverage"]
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
    parser.add_argument("--label", choices=_LABELS, default="live_model")
    parser.add_argument("--environment", type=Path, help="JSON fingerprint shared by both variants")
    args = parser.parse_args(argv)
    try:
        if args.mode == "report":
            from vanguard.scorecard import build_profile_comparison
            if not args.results or not args.baseline_profile or not args.candidate_profile:
                raise ValueError("report mode requires results and two explicit profiles")
            rows = _load_existing(args.results)
            report = build_profile_comparison(rows, baseline_profile=args.baseline_profile,
                                              candidate_profile=args.candidate_profile,
                                              baseline_workers=args.baseline_workers,
                                              candidate_workers=args.candidate_workers)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n",
                                   encoding="utf-8")
            print(json.dumps({"status": "complete", "matched_scenarios": report["matched_scenarios"],
                              "output": str(args.output)}, sort_keys=True))
            return 0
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
        kinds = {"CODE-": "software", "UI-": "ui", "APP-": "application"}
        fixture_hashes = {kind: _tree_hash(root) for kind, root in fixture_roots.items()}
        oracle_hashes = {kind: _file_hash(path) for kind, path in oracle_files.items()}
        jobs = []
        for case in scenarios["cases"]:
            kind = next(value for prefix, value in kinds.items() if case["id"].startswith(prefix))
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
            label = ("live_native_ui" if required_native else args.label) if args.live else "offline_fixture"
            base = {
                "case": case["id"], "variant": variant, "repeat": repeat, "label": label,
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
            row["attempts"] = result.get("attempts", 1)
            row["retries"] = result.get("retries", max(0, row["attempts"] - 1))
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
