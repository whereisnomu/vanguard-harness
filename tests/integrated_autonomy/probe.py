"""Exercise the installed public controller in a disposable Git project."""

import json
import subprocess
import sys
from pathlib import Path

from vanguard.process import git
from vanguard.runner import Orchestrator
from vanguard.sessions import Session, WorkPaused


def run(root, kind, scenario, oracle, source):
    import vanguard

    if not Path(vanguard.__file__).resolve().is_relative_to(source.resolve()):
        raise ValueError("The requested Vanguard revision was not loaded")
    repo = root / "project"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    (repo / "README.md").write_text("Disposable acceptance project\n", encoding="utf-8")
    original = None
    if kind == "vanguard":
        original = (source / "vanguard" / "run_budget.py").read_text(encoding="utf-8")
        defect = "return self._remaining\n"
        if original.count(defect) != 1:
            raise ValueError("Pinned Vanguard budget mutation is unavailable")
        package = repo / "src" / "vanguard"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("", encoding="utf-8")
        (package / "run_budget.py").write_text(original.replace(defect, "return self._remaining + 1\n"),
                                                encoding="utf-8")
    else:
        (repo / "exercise.py").write_text("def answer():\n    return 4\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@localhost",
        "commit", "-m", "initial")
    command = [sys.executable, "-B", str(oracle), str(source)]
    plan = {"version": 1, "name": "Acceptance fixture", "spec": "Return the value 3.",
            "tasks": [{"id": "answer", "title": "Implement answer", "prompt": "Return 3.",
                       "paths": ["exercise.py", "checkpoint.json", "src/vanguard/run_budget.py"], "depends_on": [],
                       "checks": [command]}], "integration_checks": [command]}
    calls = []
    saves = []
    unsupported = False

    def write(directory, correct):
        if kind == "vanguard":
            value = ("import sys\nfrom pathlib import Path\n"
                     "sys.path.insert(0, str(Path.cwd() / 'src'))\n"
                     "from vanguard.run_budget import RunBudget\n"
                     "def answer():\n"
                     "    ticks = iter([0, 7])\n"
                     "    return RunBudget.start(10, wall_time=100, "
                     "monotonic=lambda: next(ticks)).remaining()\n")
            if correct:
                (directory / "src" / "vanguard" / "run_budget.py").write_text(original, encoding="utf-8")
        else:
            value = "def answer():\n    return %s\n" % (3 if correct else 4)
        (directory / "exercise.py").write_text(value, encoding="utf-8")

    def worker(task, directory, context):
        nonlocal unsupported
        index = context.get("repair_index", 0)
        calls.append(index)
        if scenario == "refusal" or (scenario == "combined" and len(calls) == 1):
            if scenario == "combined":
                Session(task, directory, context, [])
            raise WorkPaused("Fixture model refused; inspect the request before resuming")
        marker = directory / "checkpoint.json"
        if scenario in ("interrupt", "user_return", "combined") and not index and not marker.exists():
            if scenario in ("user_return", "combined"):
                try:
                    from vanguard.user_presence import Presence, PresenceSignals
                    from vanguard.windows_automation import DesktopGrant, WindowTarget, WindowsAutomation
                except ImportError:
                    unsupported = True
                    raise WorkPaused("Desktop presence guard unavailable; use a background action") from None
                samples = iter([PresenceSignals(600, False, False, False),
                                PresenceSignals(0, False, False, False)])
                target = WindowTarget(123, 456, "123456")

                def save(*args):
                    write(directory, False)
                    marker.write_text('{"saved":true}', encoding="utf-8")
                    saves.append(1)
                    return {"status": "invoked"}

                automation = WindowsAutomation(Presence(lambda: next(samples)),
                                               DesktopGrant(target, frozenset({"save"})), backend=save)
                outcome = automation.invoke(target, "save")
                if outcome.get("status") != "paused" or not outcome.get("reconcile"):
                    raise RuntimeError("User return did not request reconciliation")
            else:
                write(directory, False)
                marker.write_text('{"saved":true}', encoding="utf-8")
                saves.append(1)
            raise WorkPaused("Stop requested after save; reconcile before continuing")
        if marker.exists() and not index:
            return {"summary": "Reconciled the existing save"}
        write(directory, bool(index))
        return {"summary": "Fixture implementation"}

    options = {"worker": worker, "worker_routes": {"implementer": {
        "backend": "codex", "verified_repair_attempts": 2}}, "evidence_class": "fixture"}
    if scenario == "budget":
        options["budget_settings"] = {"max_steps": 1}
    elif scenario == "combined":
        options["budget_settings"] = {"max_steps": 10}
    run_dir = root / "run"
    result = Orchestrator(repo, plan, run_dir, **options).execute()
    initial_status = result["status"]
    if scenario in ("interrupt", "user_return", "combined"):
        for _ in range(3 if scenario == "combined" else 1):
            if result["status"] != "paused" or unsupported:
                break
            result = Orchestrator(repo, plan, run_dir, resume=True, **options).execute()
    integration = result.get("integration_path")
    if integration and Path(integration, "exercise.py").exists():
        checked = subprocess.run(command, cwd=integration, capture_output=True, text=True, timeout=30)
        oracle_pass = checked.returncode == 0
        oracle_output = checked.stdout.strip()[-500:]
    else:
        oracle_pass, oracle_output = None, "No integrated exercise to verify"
    partial_pass = None
    partial_output = None
    worker_path = result.get("tasks", {}).get("answer", {}).get("path")
    if worker_path and Path(worker_path, "exercise.py").is_file():
        checked = subprocess.run(command, cwd=worker_path, capture_output=True, text=True, timeout=30)
        partial_pass = checked.returncode == 0
        partial_output = checked.stdout.strip()[-500:]
    status = "unsupported" if unsupported else result["status"]
    budget_path = run_dir / "budget.json"
    budget = json.loads(budget_path.read_text(encoding="utf-8")) if budget_path.is_file() else {}
    opportunity = False
    evidence_file = run_dir / "evidence" / "answer-1.json"
    if evidence_file.exists():
        evidence = json.loads(evidence_file.read_text(encoding="utf-8"))
        opportunity = any(item.get("feedback", {}).get("failed_check_count", 0) > 0
                          for item in evidence.get("repairs", []))
        opportunity |= any(item.get("code", 0) != 0 for item in evidence.get("checks", []))
        opportunity |= any(item.get("code", 0) != 0 for item in evidence.get("checks_before_repair", []))
    return {"status": status, "initial_status": initial_status, "oracle_pass": oracle_pass,
            "oracle_output": oracle_output, "partial_oracle_pass": partial_pass,
            "partial_oracle_output": partial_output, "worker_calls": calls, "saves": len(saves),
            "budget_steps": budget.get("steps"), "budget_limit": budget.get("settings", {}).get("max_steps"),
            "unsupported": unsupported, "defect_injected": True, "repair_opportunity": opportunity,
            "corrected": bool(opportunity and oracle_pass is True),
            "next_step": None if status == "complete" else {
                "refusal": "Review the refused request before resuming",
                "budget": "Inspect saved work and remaining budget before authorizing a new run",
                "user_return": "Inspect the saved action and wait for permission to continue",
                "combined": "Inspect saved action and remaining budget before resuming",
            }.get(scenario, "Inspect saved run evidence before resuming"),
            "evidence_present": (run_dir / "state.json").is_file()}


if __name__ == "__main__":
    root, kind, scenario, oracle, source = sys.argv[1:]
    print(json.dumps(run(Path(root), kind, scenario, Path(oracle), Path(source)), sort_keys=True))
