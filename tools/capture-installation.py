"""Record actual local versions and preserved-source hashes without copying secrets."""
import hashlib
import importlib.metadata
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from vanguard.cli import config, doctor, usage_report
from vanguard.process import git, run
from vanguard.runner import save_json
import argparse

ROOT = Path(__file__).resolve().parents[1]


def legacy_manifest():
    source = ROOT.parent / "local-agent-harness"
    if not source.exists():
        return {"source_available": False}
    records = []
    for p in sorted(source.rglob("*")):
        if not p.is_file():
            continue
        data = p.read_bytes().replace(b"\r\n", b"\n")
        target = ROOT / "legacy" / p.relative_to(source)
        if target.read_bytes().replace(b"\r\n", b"\n") != data:
            raise ValueError(f"Legacy copy differs: {p.relative_to(source)}")
        records.append({"path": p.relative_to(source).as_posix(), "sha256_lf": hashlib.sha256(data).hexdigest()})
    save_json(ROOT / "legacy.manifest.json", {"algorithm": "sha256 with CRLF normalized to LF", "files": records})
    return {"source_available": True, "preserved_files": len(records), "all_match": True}


def main():
    cfg, root = config(argparse.Namespace(config=None))
    checks = {}
    for name, argv in {
        "pytest": ["{python}", "-m", "pytest", "-q"],
        "ruff": ["{python}", "-m", "ruff", "check", "src", "tests", "tools"],
        "example_contract": [str(ROOT / ".venv/Scripts/vanguard.exe"), "validate", "examples/plan.json"],
        "pinned_source": ["{python}", "tools/fetch-upstream.py", "--verify-only"],
        "launcher_menu": ["cmd.exe", "/d", "/c", str(ROOT / "Start Vanguard.cmd")],
    }.items():
        checks[name] = run(argv, ROOT, timeout=120,
                           input_text="0\n" if name == "launcher_menu" else None)
    versions = {}
    for package in ("vanguard-harness", "honcho-ai", "pytest", "ruff"):
        versions[package] = importlib.metadata.version(package)
    sources = [
        {"project": "hermes-agent", "repository": "https://github.com/NousResearch/hermes-agent",
         "tag": "v0.23.4", "commit": git(ROOT / ".tools/sources/hermes-release", "rev-parse", "HEAD")},
        {"project": "mattpocock-skills", "repository": "https://github.com/mattpocock/skills",
         "commit": "6f7f7831a625f040a8e06a0e7954826b87ce775a", "installed_project_skills": 25},
        {"project": "honcho-hermes-plugin", "repository": "https://github.com/plastic-labs/honcho",
         "commit": "894b88321872e01702a1aa638ddfdde6ad60f173", "subdir": "hermes-plugin-honcho",
         "catalog_version": "1.2.0", "enabled": False},
        {"project": "ouroboros-ai", "package": "ouroboros-ai[mcp]", "version": "0.65.7",
         "lock": "integrations/ouroboros.requirements.txt"},
        {"project": "codex-cli", "package": "@openai/codex", "version": "0.172.0",
         "lock": "integrations/codex.package-lock.json"},
        {"project": "honcho-sdk", "package": "honcho-ai", "version": versions["honcho-ai"]}]
    save_json(ROOT / "upstream.lock.json", {"sources": sources})
    demos = []
    for state in sorted((ROOT / ".vanguard").rglob("state.json")):
        data = json.loads(state.read_text(encoding="utf-8"))
        if "run_id" not in data or not isinstance(data.get("tasks"), dict):
            continue
        tasks = {}
        for task_id, record in data["tasks"].items():
            evidence_path = state.parent / "evidence" / f"{task_id}-{record.get('attempt', 0)}.json"
            evidence = json.loads(evidence_path.read_text(encoding="utf-8")) if evidence_path.exists() else {}
            worker = evidence.get("worker", {})
            tasks[task_id] = {"status": record["status"], "attempt": record.get("attempt", 0),
                              "continued": record.get("continued", False), "error": record.get("error"),
                              "worker": {k: worker[k] for k in ("model", "backend", "context_sessions",
                                                                "auto_finalized_on_checks") if k in worker}}
        worker_types = sorted({t["worker"].get("backend", "unknown") for t in tasks.values()})
        demos.append({"run": state.parent.name, "path": state.parent.relative_to(ROOT).as_posix(),
                      "status": data["status"], "worker_types": worker_types,
                      "tasks": {k: v["status"] for k, v in data["tasks"].items()},
                      "task_details": tasks,
                      "integration_checks": data.get("integration_checks", [])})
    report = {"captured_at": datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=3))).isoformat(),
              "versions": versions, "checks": checks, "legacy": legacy_manifest(),
              "doctor": doctor(cfg, root), "demo_runs": demos,
              "external_services": {"honcho_server_connected": False, "meta_api_tested": False,
                                    "codex_worker_test": "blocked by child CLI execution policy"}}
    mcp = ROOT / ".vanguard/verification/ouroboros-mcp.json"
    if mcp.exists():
        report["ouroboros_mcp"] = json.loads(mcp.read_text(encoding="utf-8"))
    live_resume = ROOT / ".vanguard/live-resume-smoke/83a59c78/run/state.json"
    if live_resume.exists():
        report["live_qwen_context_resume"] = next((item for item in demos
                                                   if item["path"] == live_resume.parent.relative_to(ROOT).as_posix()),
                                                  None)
    live = ROOT / ".vanguard/runs/demo-460ad72128"
    if live.exists():
        report["local_model_demo_usage_including_failed_attempts"] = usage_report(live)
    save_json(ROOT / "verification.json", report)
    print(json.dumps({"checks": {k: v["code"] for k, v in checks.items()},
                      "legacy": report["legacy"], "report": str(ROOT / "verification.json")}, indent=2))
    return 0 if all(c["code"] == 0 for c in checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
