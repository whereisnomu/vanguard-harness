"""Package local-model repair observations and their minimal evidence."""

import argparse
import collections
import hashlib
import json
import statistics
import zipfile
from pathlib import Path


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def summarize(rows):
    result = {}
    for arm in ("baseline", "candidate"):
        selected = [r for r in rows if r["arm"] == arm]
        successes = [r for r in selected if r["status"] == "complete"
                     and r.get("final") and r["final"]["code"] == 0]
        times = [r["seconds"] for r in selected if "seconds" in r]
        result[arm] = {
            "attempts": len(selected), "confirmed": len(successes),
            "false_successes": sum(r["status"] == "complete" and
                                   (not r.get("final") or r["final"]["code"] != 0) for r in selected),
            "statuses": dict(collections.Counter(r["status"] for r in selected)),
            "mean_seconds": statistics.mean(times) if times else None,
            "seconds_stdev": statistics.stdev(times) if len(times) > 1 else None,
            "seconds_per_success": sum(times) / len(successes) if successes and len(times) == len(selected) else None,
            "model_calls": sum(r.get("model_calls", 0) for r in selected),
            "prompt_tokens": sum(r.get("prompt_tokens", 0) for r in selected),
            "completion_tokens": sum(r.get("completion_tokens", 0) for r in selected),
            "cost_usd": None,
        }
    return result


def package(runs, destination):
    files = {}
    summaries = {}
    for label, directory in runs:
        manifest_bytes = (directory / "manifest.json").read_bytes()
        manifest = json.loads(manifest_bytes)
        prefix = label + "/"
        files[prefix + "manifest.json"] = manifest_bytes
        for name, checksum in manifest["scripts"].items():
            data = (directory / name).read_bytes()
            if sha(data) != checksum:
                raise ValueError(f"Script changed: {name}")
            files[prefix + name] = data
        rows = []
        for path in sorted(directory.glob("*/observation.json")):
            row = json.loads(path.read_bytes())
            rows.append(row)
            base = prefix + path.parent.name + "/"
            files[base + "observation.json"] = encode(row)
            for stage, root in (("initial", path.parent / "project"),
                                ("final", path.parent / "run" / "integration")):
                for relative in ("exercise.py", "src/vanguard/run_budget.py"):
                    item = root / relative
                    if item.is_file():
                        files[base + stage + "/" + relative] = item.read_bytes()
            trace = path.parent / "run" / "evidence" / "agent-answer-1.json"
            if trace.exists():
                raw = json.loads(trace.read_bytes())
                evidence = {"model": raw.get("model"), "usage_by_call": raw.get("usage_by_call", []),
                            "tools": [{"tool": t.get("tool"), "error": t.get("error")}
                                      for t in raw.get("tools", [])]}
                files[base + "usage.json"] = encode(evidence)
        if len(rows) != 12 or len({(r["arm"], r["project"], r.get("seed")) for r in rows}) != 12:
            raise ValueError("Incomplete paired experiment")
        summaries[label] = {"manifest": manifest, "metrics": summarize(rows)}
    files["index.json"] = encode({name: sha(data) for name, data in files.items()})
    destination.mkdir(parents=True, exist_ok=True)
    archive_path = destination / "live-repair.zip"
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 12, 28, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
    report = {"scope": "live local repair only", "archive_sha256": sha(archive_path.read_bytes()),
              "experiments": summaries, "live_acceptance_complete": False,
              "limitations": ["Other scenarios and real desktop input were not run with the model.",
                              "Cost is unknown without billing evidence."]}
    (destination / "live-repair.json").write_bytes(encode(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="append", nargs=2, metavar=("LABEL", "DIRECTORY"), required=True)
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    package([(label, Path(path)) for label, path in args.run], args.destination)
