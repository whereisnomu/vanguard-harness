"""Compare saved run outcomes without invoking a model or executing checks."""

import hashlib
import json
from pathlib import Path


def _read(path):
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return value


def summarize_run(directory, usage_reader=None):
    root = Path(directory).resolve()
    state = _read(root / "state.json")
    plan = _read(root / "plan.json")
    fingerprint = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
    if fingerprint != state.get("plan_hash"):
        raise ValueError("Saved plan does not match the run fingerprint")
    tasks = state.get("tasks", {})
    if not isinstance(tasks, dict) or not isinstance(plan.get("tasks"), list):
        raise ValueError("Invalid run tasks")
    results = []
    for task in plan["tasks"]:
        tid = task["id"]
        record = tasks.get(tid, {})
        expected = len(task.get("checks", []))
        passed = None
        repairs = None
        manifests = sorted((root / "evaluation" / tid).glob("[0-9]*.json"))
        for manifest_path in manifests:
            if not manifest_path.stem.isdigit() or int(manifest_path.stem) < 1:
                continue
            attempt = int(manifest_path.stem)
            manifest = _read(manifest_path)
            if (manifest.get("schema_version") != 1 or manifest.get("task_id") != tid
                    or manifest.get("run_id") != state.get("run_id") or manifest.get("attempt") != attempt):
                raise ValueError("Evaluation manifest identity mismatch")
            events = manifest.get("events", [])
            if not isinstance(events, list) or any(not isinstance(e, dict) for e in events):
                raise ValueError("Invalid evaluation events")
            if attempt == 1:
                first = {}
                for event in events:
                    index = event.get("operation")
                    if (event.get("phase") == "acceptance" and event.get("status") == "completed"
                            and type(index) is int and 0 <= index < expected and type(event.get("code")) is int):
                        first.setdefault(index, event["code"])
                if any(code != 0 for code in first.values()):
                    passed = False
                elif expected and len(first) == expected:
                    passed = True
            repairs = (repairs or 0) + sum(
                e.get("phase") == "verification_repair" and e.get("kind") == "worker"
                and e.get("status") == "incomplete" for e in events)
        results.append({"task_id": tid, "status": record.get("status"),
                        "attempts": record.get("attempt"), "first_pass": passed,
                        "repair_calls_observed": repairs})
    known = [r["first_pass"] for r in results if r["first_pass"] is not None]
    usage = usage_reader(root) if usage_reader else None
    return {"run_id": state.get("run_id"), "plan_hash": fingerprint, "base": state.get("base"),
            "status": state.get("status"), "tasks": results,
            "first_pass": {"passed": sum(known), "known": len(known), "unknown": len(results) - len(known)},
            "usage": ({"api_tokens": usage.get("tokens_reported_by_api"),
                       "codex_tokens": usage.get("codex_cli_usage")} if usage else None)}


def compare_runs(directories, usage_reader=None):
    if len(directories) < 2:
        raise ValueError("Select at least two runs")
    runs = [summarize_run(path, usage_reader) for path in directories]
    baselines = {(r["plan_hash"], r["base"]) for r in runs}
    unique = len({r["run_id"] for r in runs}) == len(runs)
    comparable = len(baselines) == 1 and runs[0]["base"] is not None and unique
    return {"schema_version": 1, "comparable": comparable, "runs": runs,
            "note": "Comparable means the saved plan and base match. Model, environment and independent "
                    "quality review must be checked separately. Missing evidence is unknown."}
