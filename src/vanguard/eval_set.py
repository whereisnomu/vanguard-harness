"""Deterministic controller regression eval set.

Each case is a small task with scripted worker output and expected evidence:
run status, task status, repairs, worker calls, evidence files and the derived
approval gate. No model or network call is made. These checks catch controller
regressions; they do not measure model quality.
"""

from __future__ import annotations

import copy
import gc
import json
import tempfile
from pathlib import Path

from .gate import evaluate as evaluate_gate
from .process import git
from .runner import Orchestrator
from .sessions import WorkPaused, checkpoint_path


def _file_check(name):
    return ["{python}", "-c",
            f"from pathlib import Path; assert Path('{name}').read_text(encoding='utf-8') == 'ok'"]


OK_CHECK = _file_check("one.txt")
INTEGRATION_CHECK = ["{python}", "-c", "print('integration ok')"]


def _run_plan(**overrides):
    task = {
        "id": "one", "title": "Create one.txt", "prompt": "Create one.txt",
        "depends_on": [], "paths": ["one.txt"], "checks": [OK_CHECK],
    }
    plan = {
        "version": 1, "name": "Regression eval", "spec": "Create one.txt with valid content.",
        "tasks": [task], "integration_checks": [INTEGRATION_CHECK],
    }
    plan.update(overrides)
    return plan


def _dependency_plan():
    return {
        "version": 1, "name": "Dependency eval", "spec": "A failed dependency blocks its dependent.",
        "tasks": [
            {"id": "one", "title": "Create one.txt", "prompt": "Create one.txt",
             "depends_on": [], "paths": ["one.txt"], "checks": [OK_CHECK]},
            {"id": "two", "title": "Create two.txt", "prompt": "Create two.txt",
             "depends_on": ["one"], "paths": ["two.txt"],
             "checks": [_file_check("two.txt")]},
        ],
        "integration_checks": [INTEGRATION_CHECK],
    }


def _gate_plan(*, risk_review, checks, paths):
    return {
        "version": 1, "name": "Gate eval", "spec": "Check the derived approval gate.",
        "tasks": [{"id": "one", "title": "Touch a file", "prompt": "Touch a file",
                   "depends_on": [], "paths": list(paths), "checks": [list(check) for check in checks]}],
        "integration_checks": [], "risk_review": risk_review,
    }


LOW_RISK = {"risk": "low", "human_gate_required": False}

CASES = (
    {
        "id": "first-pass",
        "goal": "A correct worker change passes checks and merges on the first pass.",
        "kind": "run",
        "plan": _run_plan(),
        "worker": [{"write": {"one.txt": "ok"}}],
        "expected": {
            "status": "complete",
            "task_status": {"one": "merged"},
            "gate_required": True,
            "evidence_files": ["state.json", "evidence/one-1.json", "evaluation/one/1.json"],
            "repairs": {"one": 0},
            "worker_calls": {"one": 1},
            "integration_files": ["README.md", "one.txt"],
            "user_repo_clean": True,
        },
    },
    {
        "id": "bounded-repair",
        "goal": "A failed check gets one bounded repair pass and then merges.",
        "kind": "run",
        "plan": _run_plan(),
        "worker": [{"write": {"one.txt": "bad"}}, {"write": {"one.txt": "ok"}}],
        "worker_routes": {"implementer": {"backend": "codex", "verified_repair_attempts": 1}},
        "expected": {
            "status": "complete",
            "task_status": {"one": "merged"},
            "gate_required": True,
            "evidence_files": ["state.json", "evidence/one-1.json", "evaluation/one/1.json"],
            "repairs": {"one": 1},
            "worker_calls": {"one": 2},
            "integration_files": ["README.md", "one.txt"],
            "user_repo_clean": True,
        },
    },
    {
        "id": "failed-check",
        "goal": "A wrong change fails acceptance and never merges.",
        "kind": "run",
        "plan": _run_plan(),
        "worker": [{"write": {"one.txt": "bad"}}],
        "expected": {
            "status": "failed",
            "task_status": {"one": "failed"},
            "task_error_contains": {"one": "Task acceptance check failed"},
            "gate_required": True,
            "evidence_files": ["state.json", "evidence/one-1.json"],
            "repairs": {"one": 0},
            "worker_calls": {"one": 1},
            "user_repo_clean": True,
        },
    },
    {
        "id": "scope-violation",
        "goal": "A worker edit outside its allowed paths fails before acceptance.",
        "kind": "run",
        "plan": _run_plan(),
        "worker": [{"write": {"README.md": "changed", "one.txt": "ok"}}],
        "expected": {
            "status": "failed",
            "task_status": {"one": "failed"},
            "task_error_contains": {"one": "Write scope violation"},
            "gate_required": True,
            "repairs": {"one": None},
            "worker_calls": {"one": 1},
            "user_repo_clean": True,
        },
    },
    {
        "id": "red-gate",
        "goal": "A declared RED check fails before the worker and passes after the change.",
        "kind": "run",
        "plan": _run_plan(tasks=[{
            "id": "one", "title": "Create one.txt", "prompt": "Create one.txt",
            "depends_on": [], "paths": ["one.txt"], "checks": [OK_CHECK],
            "red": {"check": 0, "contains": "FileNotFoundError"},
        }]),
        "worker": [{"write": {"one.txt": "ok"}}],
        "expected": {
            "status": "complete",
            "task_status": {"one": "merged"},
            "gate_required": True,
            "evidence_files": ["state.json", "evidence/red-one-1.json",
                               "evidence/one-1.json", "evaluation/one/1.json"],
            "repairs": {"one": 0},
            "worker_calls": {"one": 1},
            "integration_files": ["README.md", "one.txt"],
            "user_repo_clean": True,
        },
    },
    {
        "id": "red-gate-not-reproduced",
        "goal": "A RED check that already passes stops the task before the worker runs.",
        "kind": "run",
        "plan": _run_plan(tasks=[{
            "id": "one", "title": "Create one.txt", "prompt": "Create one.txt",
            "depends_on": [], "paths": ["one.txt"],
            "checks": [["{python}", "-c", "print('already green')"]],
            "red": {"check": 0, "contains": "FileNotFoundError"},
        }]),
        "worker": [{"write": {"one.txt": "ok"}}],
        "expected": {
            "status": "failed",
            "task_status": {"one": "failed"},
            "task_error_contains": {"one": "RED gate did not reproduce"},
            "gate_required": True,
            "evidence_files": ["state.json", "evaluation/one/1.json"],
            "worker_calls": {},
            "user_repo_clean": True,
        },
    },
    {
        "id": "paused-resume",
        "goal": "A paused task resumes in the same attempt without a new worker failure.",
        "kind": "run",
        "resume": True,
        "plan": _run_plan(),
        "worker": [{"pause": "fixture pause"}, {"write": {"one.txt": "ok"}}],
        "expected": {
            "first_status": "paused",
            "status": "complete",
            "task_status": {"one": "merged"},
            "attempts": {"one": 1},
            "gate_required": True,
            "evidence_files": ["state.json", "evidence/one-1.json", "evaluation/one/1.json"],
            "repairs": {"one": 0},
            "worker_calls": {"one": 2},
            "integration_files": ["README.md", "one.txt"],
            "user_repo_clean": True,
        },
    },
    {
        "id": "dependency-failure",
        "goal": "A failed task blocks its dependent and the dependent worker never runs.",
        "kind": "run",
        "plan": _dependency_plan(),
        "worker": {
            "one": [{"raise": "fixture failure"}],
            "two": [{"write": {"two.txt": "ok"}}],
        },
        "expected": {
            "status": "failed",
            "task_status": {"one": "failed", "two": "blocked"},
            "task_error_contains": {"one": "fixture failure", "two": "Dependency failed"},
            "gate_required": True,
            "worker_calls": {"one": 1},
            "user_repo_clean": True,
        },
    },
    {
        "id": "gate-low-risk-read-only",
        "goal": "A low-risk plan with read-only checks needs no human gate.",
        "kind": "gate",
        "plan": _gate_plan(risk_review=LOW_RISK, checks=[["pytest", "-q"]], paths=["src/app.py"]),
        "expected": {"gate_required": False},
    },
    {
        "id": "gate-risky-check",
        "goal": "A command outside the read-only allowlist needs a human even when declared low risk.",
        "kind": "gate",
        "plan": _gate_plan(risk_review=LOW_RISK, checks=[["{python}", "-c", "print(1)"]],
                           paths=["src/app.py"]),
        "expected": {"gate_required": True,
                     "gate_summary_contains": "outside the read-only allowlist"},
    },
)


def _init_repo(repo):
    repo.mkdir(parents=True)
    git(repo, "init", "-b", "main")
    (repo / "README.md").write_text("Baseline project\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=Eval", "-c", "user.email=eval@localhost", "commit", "-m", "initial")
    return git(repo, "rev-parse", "HEAD")


def _scripted_worker(actions):
    calls = {}

    def worker(task, directory, context):
        task_id = task["id"]
        task_actions = (actions.get(task_id, [{"raise": f"No scripted action for {task_id}"}])
                        if isinstance(actions, dict) else actions)
        calls[task_id] = calls.get(task_id, 0) + 1
        action = task_actions[min(calls[task_id] - 1, len(task_actions) - 1)]
        if "raise" in action:
            raise ValueError(action["raise"])
        if "pause" in action:
            checkpoint = checkpoint_path(Path(context["run_dir"]), task_id, context["attempt"])
            checkpoint.parent.mkdir(parents=True, exist_ok=True)
            checkpoint.write_text("{}", encoding="utf-8")
            raise WorkPaused(action["pause"])
        root = Path(directory).resolve()
        for relative, content in action.get("write", {}).items():
            target = (root / relative).resolve()
            if not target.is_relative_to(root):
                raise ValueError("Scripted eval worker path escapes the worktree")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        return {"summary": "scripted regression eval worker; no LLM"}

    return worker, calls


def _relative_files(directory, *, skip_git=False):
    directory = Path(directory)
    if not directory.is_dir():
        return []
    files = []
    for path in directory.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(directory)
        if skip_git and relative.parts and relative.parts[0] == ".git":
            continue
        files.append(relative.as_posix())
    return sorted(files)


def _evidence_files(run_dir):
    files = []
    for subdirectory in ("evidence", "evaluation"):
        files.extend(f"{(Path(run_dir) / subdirectory).name}/{name}"
                     for name in _relative_files(Path(run_dir) / subdirectory))
    if (Path(run_dir) / "state.json").is_file():
        files.append("state.json")
    return sorted(files)


def _repairs(run_dir, task_ids):
    result = {}
    for task_id in task_ids:
        path = Path(run_dir) / "evidence" / f"{task_id}-1.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            result[task_id] = None
            continue
        entries = data.get("repairs", []) if isinstance(data, dict) else None
        result[task_id] = len(entries) if isinstance(entries, list) else None
    return result


def _run_actual(case):
    with tempfile.TemporaryDirectory(prefix="vanguard-eval-") as temporary:
        base = Path(temporary).resolve()
        repo = base / "repo"
        head = _init_repo(repo)
        run_dir = base / "state" / "run"
        worker, calls = _scripted_worker(case["worker"])
        plan = copy.deepcopy(case["plan"])
        routes = copy.deepcopy(case.get("worker_routes"))
        orchestrator = Orchestrator(
            repo, plan, run_dir, worker=worker, worker_routes=routes, timeout=60,
        )
        result = orchestrator.execute()
        first_status = result.get("status")
        resumed = None
        if case.get("resume"):
            resumed = Orchestrator(repo, copy.deepcopy(case["plan"]), run_dir,
                                   worker=worker, worker_routes=routes, timeout=60, resume=True)
            result = resumed.execute()
        gate = evaluate_gate(plan)
        task_ids = [task["id"] for task in plan["tasks"]]
        tasks = {task_id: {"status": result["tasks"][task_id].get("status"),
                           "error": result["tasks"][task_id].get("error")}
                 for task_id in task_ids}
        integration = result.get("integration_path")
        actual = {
            "first_status": first_status,
            "status": result.get("status"),
            "attempts": {task_id: result["tasks"][task_id].get("attempt") for task_id in task_ids},
            "tasks": tasks,
            "task_status": {task_id: value["status"] for task_id, value in tasks.items()},
            "gate_required": gate["required"],
            "gate_summary": " | ".join(gate["summary"]),
            "evidence_files": _evidence_files(run_dir),
            "repairs": _repairs(run_dir, task_ids),
            "worker_calls": calls,
            "integration_files": _relative_files(integration, skip_git=True) if integration else [],
            "user_repo_clean": (git(repo, "status", "--porcelain") == ""
                                and git(repo, "rev-parse", "HEAD") == head),
        }
        # Release run objects and SQLite handles before Windows removes the temp directory.
        del orchestrator, resumed, result
        gc.collect()
        return actual


def _gate_actual(case):
    gate = evaluate_gate(copy.deepcopy(case["plan"]))
    return {"gate_required": gate["required"], "gate_summary": " | ".join(gate["summary"])}


def _compare(actual, expected):
    failures = []
    for key, wanted in expected.items():
        if key == "task_error_contains":
            for task_id, text in wanted.items():
                task = (actual.get("tasks") or {}).get(task_id) or {}
                if text not in (task.get("error") or ""):
                    failures.append({"key": key, "task_id": task_id, "expected_contains": text,
                                     "actual": task.get("error")})
            continue
        if key == "gate_summary_contains":
            if wanted not in (actual.get("gate_summary") or ""):
                failures.append({"key": key, "expected_contains": wanted,
                                 "actual": actual.get("gate_summary")})
            continue
        if key not in actual:
            failures.append({"key": key, "message": "unknown expectation key"})
            continue
        have = actual[key]
        if isinstance(wanted, list) and isinstance(have, list):
            missing = [item for item in wanted if item not in have]
            if missing:
                failures.append({"key": key, "missing": missing, "actual": have})
            continue
        if have != wanted:
            failures.append({"key": key, "expected": wanted, "actual": have})
    return failures


def run_case(case):
    try:
        actual = _gate_actual(case) if case.get("kind") == "gate" else _run_actual(case)
    except Exception as error:  # report evaluator failures as a failed case
        return {"id": case["id"], "goal": case.get("goal", ""), "ok": False,
                "failures": [{"key": "execution", "message": f"{type(error).__name__}: {error}"}],
                "expected": case.get("expected", {}), "actual": None}
    failures = _compare(actual, case.get("expected", {}))
    return {"id": case["id"], "goal": case.get("goal", ""), "ok": not failures,
            "failures": failures, "expected": case.get("expected", {}), "actual": actual}


def run_eval_set(case_ids=None):
    by_id = {case["id"]: case for case in CASES}
    if case_ids:
        results = []
        for case_id in case_ids:
            if case_id in by_id:
                results.append(run_case(by_id[case_id]))
            else:
                results.append({"id": case_id, "goal": "", "ok": False,
                                "failures": [{"key": "case", "message": "unknown eval case"}],
                                "expected": {}, "actual": None})
    else:
        results = [run_case(case) for case in CASES]
    passed = sum(1 for result in results if result["ok"])
    return {
        "ok": passed == len(results), "total": len(results), "passed": passed,
        "failed": len(results) - passed, "model_required": False,
        "note": "Deterministic controller regression evals. They check Vanguard behavior, "
                "not model quality.",
        "cases": results,
    }
