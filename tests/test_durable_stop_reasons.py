"""Controller ledger, check budgets, and unchanged continuation contracts."""
import json
from pathlib import Path

import pytest
from test_runner import contract, repo, task, worker  # noqa: F401 - shared pytest fixture

from vanguard import cli, runner
from vanguard.agents import LocalWorker
from vanguard.sessions import Session, UncertainAction, WorkPaused


LEDGER = "stop-reasons.jsonl"
SECRET = "SYNTHETIC_PRIVATE_INPUT\n" * 500
COMMAND = ["{python}", "-c", "pass"]


def read_stops(root):
    return [json.loads(line) for line in (root / LEDGER).read_bytes().splitlines()] if (
        root / LEDGER).is_file() else []


def stop(state, status, reason, action, error_type, task_id=None, attempt=None):
    value = {"version": 1, "run_id": state["run_id"], "scope": "run", "attempt": attempt,
             "status": status, "reason": reason, "next_action": action, "error_type": error_type}
    if task_id is not None:
        value.update(scope="task", task_id=task_id)
    return value


def terminal_events(root):
    events = map(json.loads, (root / "events.jsonl").read_text(encoding="utf-8").splitlines())
    return [{k: v for k, v in e.items() if k != "at"} for e in events
            if e["event"] in ("task_failed", "task_paused", "run_finished")]


def test_checkout_default():
    cfg, _ = cli.config(type("Args", (), {"config": None})())
    assert cfg["check_timeout"] == 900
    assert cfg["api_timeout"] == 120


@pytest.mark.parametrize("override", [None, 37])
def test_cli_check_fallback_and_override(tmp_path, monkeypatch, capsys, override):
    config = tmp_path / "config.toml"
    prefix = f"check_timeout = {override}\n" if override is not None else ""
    config.write_text(prefix + 'default_profile = "synthetic"\n[profiles.synthetic]\nbackend = "local"\n',
                      encoding="utf-8")
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(contract([task("one")])), encoding="utf-8")
    root = tmp_path / "control" / "runs" / "run"
    seen = []

    def execute(controller):
        seen.append(controller.timeout)
        return {"status": "paused", "integration_branch": "fixture", "integration_path": str(root),
                "tasks": {"one": {"status": "paused"}}}

    monkeypatch.setattr(runner.Orchestrator, "execute", execute)
    assert cli.main(["--config", str(config), "run", str(plan), "--repo", str(tmp_path),
                     "--run-dir", str(root)]) == 75
    assert seen == [300 if override is None else override]
    assert json.loads(capsys.readouterr().out) == {
        "status": "paused", "run_dir": str(root), "integration_branch": "fixture",
        "integration_path": str(root), "tasks": {"one": "paused"},
    }


@pytest.mark.parametrize("override", [None, 37])
def test_controller_passes_per_check_budget(repo, tmp_path, monkeypatch, override):  # noqa: F811
    calls = []
    actual_run = runner.run

    def intercept(argv, cwd, *args, **kwargs):
        if argv == COMMAND:
            calls.append((Path(cwd).name, *args))
            return {"argv": argv, "code": 0, "timeout": False, "output": "", "seconds": 0}
        return actual_run(argv, cwd, *args, **kwargs)

    monkeypatch.setattr(runner, "run", intercept)
    plan = {**contract([task("one", checks=[COMMAND])]), "integration_checks": [COMMAND]}
    root = tmp_path / "control" / "runs" / "run"
    kwargs = {} if override is None else {"timeout": override}
    assert runner.Orchestrator(repo, plan, root, worker, **kwargs).execute()["status"] == "complete"
    bound = 300 if override is None else override
    assert calls == [("one-1", bound), ("integration", bound), ("integration", bound)]
    assert not (root / LEDGER).exists()


@pytest.mark.parametrize(("exception", "reason", "error_type"), [
    (RuntimeError, "unexpected_failure", "exception"),
    (UncertainAction, "uncertain_effect", "uncertain_action"),
])
def test_failure_blocked_and_retry_preserve_existing_contract(repo, tmp_path, exception, reason, error_type):  # noqa: F811
    root = tmp_path / "control" / "runs" / "run"
    one = {**task("one"), "prompt": SECRET}
    plan = contract([task("three", ["two"]), one, task("two", ["one"])])
    raised = type(SECRET, (exception,), {})

    def broken(*args):
        raise raised(SECRET)

    failed = runner.Orchestrator(repo, plan, root, broken).execute()
    assert failed["status"] == "failed"
    assert failed["tasks"]["one"]["error"] == SECRET
    assert failed["tasks"]["two"] == {"status": "blocked", "attempt": 0, "error": "Dependency failed"}
    assert "stop_reason" not in failed["tasks"]["one"]
    assert terminal_events(root) == [{"event": "task_failed", "task": "one", "error": SECRET},
                                     {"event": "run_finished", "status": "failed"}]
    assert read_stops(root) == [stop(failed, "failed", reason, "inspect_task", error_type, "one", 1),
                                stop(failed, "blocked", "unknown", "inspect_dependencies", None, "two", 0),
                                stop(failed, "blocked", "unknown", "inspect_dependencies", None, "three", 0)]
    original = (root / LEDGER).read_bytes()
    assert b"SYNTHETIC_PRIVATE_INPUT" not in original
    assert all(len(line) <= 512 for line in original.splitlines(keepends=True))
    resumed = runner.Orchestrator(repo, plan, root, pytest.fail, resume=True).execute()
    assert resumed["tasks"] == failed["tasks"]
    assert (root / LEDGER).read_bytes() == original
    retried = runner.Orchestrator(repo, plan, root, broken, resume=True, retry_failed=True).execute()
    assert retried["tasks"]["one"]["attempt"] == 2
    assert retried["tasks"]["one"]["path"] != failed["tasks"]["one"]["path"]
    assert (root / LEDGER).read_bytes().startswith(original)
    assert read_stops(root)[3:] == [stop(retried, "failed", reason, "inspect_task", error_type, "one", 2),
                                    stop(retried, "blocked", "unknown", "inspect_dependencies", None, "two", 0),
                                    stop(retried, "blocked", "unknown", "inspect_dependencies", None, "three", 0)]


@pytest.mark.parametrize(("phase", "timed_out", "message"), [
    ("red", True, "RED gate did not reproduce the expected failing behavior"),
    ("acceptance", True, "Task acceptance check failed; inspect evidence"),
    ("acceptance", False, "Task acceptance check failed; inspect evidence"),
    ("integration", True, "Merged task regressed acceptance checks"),
    ("final", True, None),
    ("final", False, None),
])
def test_check_stops_use_structured_timeout_and_preserve_results(repo, tmp_path, monkeypatch,  # noqa: F811
                                                                 phase, timed_out, message):
    root = tmp_path / "control" / "runs" / "run"
    original = runner.Orchestrator.observe_check
    failed_check = {"argv": COMMAND, "code": 124, "timeout": timed_out, "output": SECRET, "seconds": 0}
    actual_run = runner.run

    def fake_run(argv, cwd, *args, **kwargs):
        if argv == COMMAND:
            return {**failed_check, "code": 0, "timeout": False}
        return actual_run(argv, cwd, *args, **kwargs)

    def observe(self, key, current_phase, index, argv, directory, **kwargs):
        if current_phase == phase:
            return failed_check
        return original(self, key, current_phase, index, argv, directory, **kwargs)

    monkeypatch.setattr(runner, "run", fake_run)
    monkeypatch.setattr(runner.Orchestrator, "observe_check", observe)
    item = task("one", checks=[COMMAND, COMMAND])
    if phase == "red":
        item["red"] = {"check": 0, "contains": SECRET[:24]}
    plan = {**contract([item]), "integration_checks": [COMMAND, COMMAND]}
    state = runner.Orchestrator(repo, plan, root, worker).execute()
    assert state["status"] == "failed"
    reason = "timeout" if timed_out else "unexpected_failure"
    code = "check_timeout" if timed_out else "check_failure"
    if phase == "final":
        assert state["integration_checks"] == [failed_check, failed_check]
        assert state["tasks"]["one"]["status"] == "merged"
        expected = stop(state, "failed", reason, "inspect_run", code)
        assert terminal_events(root) == [{"event": "run_finished", "status": "failed"}]
    else:
        assert state["tasks"]["one"]["error"] == message
        assert terminal_events(root) == [{"event": "task_failed", "task": "one", "error": message},
                                         {"event": "run_finished", "status": "failed"}]
        expected = stop(state, "failed", reason, "inspect_task", code, "one", 1)
        if phase == "acceptance":
            evidence = json.loads((root / "evidence" / "one-1.json").read_text(encoding="utf-8"))
            assert evidence["checks"] == [failed_check, failed_check]
            assert evidence["worker"] == {"summary": "fixture worker; no LLM"}
    assert read_stops(root) == [expected]


@pytest.mark.parametrize("mode", ["user_pause", "budget_or_stagnation", "unknown"])
def test_pause_followed_by_same_attempt_resume_and_no_duplicate(repo, tmp_path, mode):  # noqa: F811
    root = tmp_path / "control" / "runs" / "run"
    plan = contract([task("one")])
    seen = []

    class Client:
        model = "fixture"

        def complete(self, *args):
            return {"role": "assistant", "content": "synthetic"}, {}

    def pause(t, directory, context):
        seen.append((directory, context["attempt"]))
        if mode == "budget_or_stagnation":
            return LocalWorker(Client(), max_context_chars=1)(t, directory, context)
        session = Session(t, directory, context, [])
        if mode == "user_pause":
            context["cancel"].set()
            session.pause(SECRET)
        raise WorkPaused("Session budget reached; use resume to continue the saved task")

    paused = runner.Orchestrator(repo, plan, root, pause).execute()
    assert paused["status"] == "paused"
    assert terminal_events(root) == [{"event": "task_paused", "task": "one",
                                      "reason": paused["tasks"]["one"]["error"]},
                                     {"event": "run_finished", "status": "paused"}]
    assert read_stops(root) == [stop(paused, "paused", mode, "resume_task", "work_paused", "one", 1)]
    previous = (root / LEDGER).read_bytes()
    assert b"SYNTHETIC_PRIVATE_INPUT" not in previous

    def finish(t, directory, context):
        seen.append((directory, context["attempt"]))
        Session(t, directory, context, []).recover()
        return worker(t, directory, context)

    final = runner.Orchestrator(repo, plan, root, finish, resume=True).execute()
    assert final["status"] == "complete"
    assert seen == [(Path(paused["tasks"]["one"]["path"]), 1)] * 2
    again = runner.Orchestrator(repo, plan, root, pytest.fail, resume=True).execute()
    assert again["status"] == "complete"
    assert (root / LEDGER).read_bytes() == previous


@pytest.mark.parametrize("from_wait", [False, True])
def test_interruption_keeps_original_exception_and_run_scope(repo, tmp_path, monkeypatch, from_wait):  # noqa: F811
    root = tmp_path / "control" / "runs" / "run"
    plan = contract([task("one")])
    interrupt = KeyboardInterrupt(SECRET)

    def interrupted(*args, **kwargs):
        raise interrupt

    if from_wait:
        monkeypatch.setattr(runner, "wait", interrupted)
    with pytest.raises(KeyboardInterrupt) as captured:
        runner.Orchestrator(repo, plan, root, worker if from_wait else interrupted).execute()
    assert captured.value is interrupt
    state = json.loads((root / "state.json").read_text(encoding="utf-8"))
    assert state["status"] == "interrupted"
    assert state["tasks"]["one"]["status"] == "running"
    assert terminal_events(root) == []
    assert read_stops(root) == [stop(state, "interrupted", "user_pause" if from_wait else "unknown",
                                     "resume_run", "keyboard_interrupt")]


def test_ledger_io_failure_does_not_replace_worker_failure(repo, tmp_path):  # noqa: F811
    root = tmp_path / "control" / "runs" / "run"
    (root / LEDGER).mkdir(parents=True)

    def fail(*args):
        raise RuntimeError("original worker failure")

    state = runner.Orchestrator(repo, contract([task("one")]), root, fail).execute()
    assert state["status"] == "failed"
    assert state["tasks"]["one"]["error"] == "original worker failure"
