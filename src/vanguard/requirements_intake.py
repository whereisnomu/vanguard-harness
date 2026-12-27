"""Durable local checkpoints for user requests that have not been planned yet."""

import hashlib
import json
import re
import sys
import uuid
from contextlib import nullcontext
from pathlib import Path

from .agents import read_bounded
from .coordination import FileLock
from .requirements_formalizer import formalize
from .storage import read_json, save_json

_FILENAME = "requirements.json"


def start(jobs, route, request, repo, options, *, goal_id=None):
    state = {"version": 1, "route": route, "request": request.strip(),
             "repo": str(Path(repo).expanduser().resolve()), "options": options,
             "confirmed_answers": {}}
    if route == "import":
        state["payload_sha256"] = hashlib.sha256(request.encode()).hexdigest()
    decision = _decide(state)
    from .goals import GoalStore

    store = GoalStore(Path(jobs).parent / "goals")
    objective = decision["objective"]
    if goal_id is None:
        goal = store.create(repo, objective)
    else:
        goal = store.get(goal_id, repo)
        if not store.matches(goal, objective) or goal["status"] != "active" or goal["run_id"]:
            raise ValueError("Goal does not match this new request")
    state["goal_id"] = decision["goal_id"] = goal["id"]
    job = None
    if decision["gaps"]:
        job = Path(jobs) / uuid.uuid4().hex[:12]
        job.mkdir(parents=True, exist_ok=False)
        save_json(job / _FILENAME, state)
    return job, state, decision


def resume_lock(jobs, intake_id):
    """Serialize submissions before reading answers or invoking an external planner."""
    if intake_id is None:
        return nullcontext()
    if not isinstance(intake_id, str) or not re.fullmatch(r"[0-9a-f]{12}", intake_id):
        raise ValueError("Invalid intake_id")
    job = Path(jobs) / intake_id
    if not load_pending(jobs, job):
        raise ValueError("Unknown or completed intake")
    return FileLock(job / "requirements.lock")


def load_pending(jobs, directory):
    """Recognize only intake checkpoints under this configuration's job store."""
    job = Path(directory).expanduser().resolve()
    if (job.parent != Path(jobs).resolve() or not re.fullmatch(r"[0-9a-f]{12}", job.name)
            or job.name != Path(directory).name or (job / _FILENAME).resolve().parent != job):
        return None
    # A saved job plan or a run is not a new request and must never be re-formalized.
    if (job / "plan.json").exists() or (job / "state.json").exists():
        return None
    state = read_json(job / _FILENAME)
    if state is not None and (not isinstance(state, dict) or state.get("version") != 1):
        raise ValueError("Unsupported requirements checkpoint")
    return state


def _decide(state, answers=None):
    subject = state["request"]
    if state["route"] == "import":
        if hashlib.sha256(subject.encode()).hexdigest() != state.get("payload_sha256"):
            raise ValueError("The reviewed session payload has changed")
    decision = formalize(
        subject, kind="research" if state["route"] in ("research", "mcp-research", "desktop-research") else "task",
        confirmed_answers=state["confirmed_answers"], answers=answers)
    if state.get("goal_id"):
        decision["goal_id"] = state["goal_id"]
    return decision


def collect(job, state, decision=None, *, answers_file=None, answers=None, ask=None, interactive=True):
    if not state.get("goal_id"):
        # Older pending intakes acquire a goal once, without re-interviewing.
        from .goals import GoalStore

        initial = _decide(state)
        goal = GoalStore(Path(job).parent.parent / "goals").create(state["repo"], initial["objective"])
        state["goal_id"] = goal["id"]
        save_json(job / _FILENAME, state)
        decision = {**initial, "goal_id": goal["id"]}
    def apply(answers):
        updated = _decide(state, answers)
        if updated["confirmed_answers"] != state["confirmed_answers"]:
            state["confirmed_answers"] = updated["confirmed_answers"]
            save_json(job / _FILENAME, state)
        return updated

    if answers is not None:
        return apply(answers)
    if answers_file is not None:
        try:
            answers = json.loads(read_bounded(answers_file))
        except (ValueError, UnicodeError):
            raise ValueError("Файл ответов должен содержать объект JSON с ID вопросов.") from None
        if not isinstance(answers, dict):
            raise ValueError("Файл ответов должен содержать объект JSON с ID вопросов.")
        return apply(answers)

    decision = _decide(state) if decision is None else decision
    if ask or (interactive and sys.stdin.isatty() and sys.stderr.isatty()):
        errors = {}
        for gap in decision["gaps"]:
            field = gap["id"]
            try:
                if ask:
                    value = ask(gap)
                    if value is None:
                        break
                else:
                    print(f"[{field}] {gap['question']} (Enter — отложить)", file=sys.stderr, flush=True)
                    value = input()
            except (EOFError, OSError):
                break
            if value.strip():
                decision = apply({field: value})
                errors.update(decision["answer_errors"])
        decision["answer_errors"] = errors
    return decision


def waiting(job, decision, config_path):
    argv = [sys.executable, "-m", "vanguard"]
    if config_path is not None:
        argv.extend(("--config", str(config_path)))
    argv.extend(("resume", str(job)))
    return {"status": "awaiting_requirements", "intake_id": job.name, "goal_id": decision.get("goal_id"),
            "job_dir": str(job), "gaps": decision["gaps"],
            "answer_errors": decision["answer_errors"], "resume_argv": argv,
            "next": "Выполните resume_argv; без терминала добавьте --answers-file с JSON-объектом ответов по ID."}


def complete(job, state):
    if job is not None:
        save_json(job / _FILENAME, {**state, "completed": True})


def receive(jobs, route, request, repo, options, *, intake_id=None, answers=None, ask=None, goal_id=None):
    """Continue only an unchanged request in the same project and channel."""
    if intake_id is None:
        if answers is not None:
            raise ValueError("Supply the intake_id for these answers")
        job, state, decision = start(jobs, route, request, repo, options, goal_id=goal_id)
    else:
        if goal_id is not None:
            raise ValueError("Use intake_id alone when resuming an intake")
        if not isinstance(intake_id, str) or not re.fullmatch(r"[0-9a-f]{12}", intake_id):
            raise ValueError("Invalid intake_id")
        job = Path(jobs) / intake_id
        state = load_pending(jobs, job)
        if (not state or state.get("completed") or state["route"] != route
                or state["repo"] != str(Path(repo).resolve()) or state["request"] != request.strip()
                or state["options"] != options):
            raise ValueError("Intake does not match the project, request or options")
        decision = None
    if job is not None:
        decision = collect(job, state, decision, answers=answers, ask=ask, interactive=False)
    return job, state, decision


def questions(job, decision):
    return {"status": "awaiting_requirements", "intake_id": job.name, "goal_id": decision.get("goal_id"),
            "gaps": decision["gaps"],
            "answer_errors": decision["answer_errors"],
            "next": "Повторите вызов с исходными параметрами, intake_id и answers по ID вопросов."}
