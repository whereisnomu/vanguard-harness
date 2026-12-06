import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from vanguard import agents, evaluation, process, sessions
from vanguard.agents import LocalSession, LocalWorker


def call(tool, **args):
    return {"id": tool, "function": {"name": tool, "arguments": json.dumps(args)}}


def invoke(env, tool, **args):
    env.session.data["pending"].append(call(tool, **args))
    env.worker.execute_pending(env.task, env.directory, env.context, env.session, lambda: None)
    return env.session.data["events"][-1]


def resume(env, **options):
    env.context.update(options)
    env.session = LocalSession(env.task, env.directory, env.context, [])
    env.session.recover()
    env.context["session"] = env.session
    env.worker = LocalWorker(None)


REFRAME = {"observed_fact": "The fixture exited with code 1.",
           "current_hypothesis": "The input does not match the fixture.",
           "alternative_hypothesis": "The fixture itself changed.",
           "distinguishing_check": "fixture proposed-but-not-run",
           "next_action_change": "overwrite owned.txt"}


def fail_twice(env):
    assert not invoke(env, "run_check", index=0)["error"]
    assert invoke(env, "run_check", index=0)["result"]["reframe_required"]


@pytest.fixture
def worker_env(tmp_path, monkeypatch):
    directory = tmp_path / "project"
    directory.mkdir()
    target = directory / "owned.txt"
    target.write_text("original", encoding="utf-8")
    task = {"id": "reframe", "title": "Fixture", "paths": ["owned.txt"],
            "checks": [["fixture", "one"], ["fixture", "two"], ["fixture", "one"]]}
    context = {"spec": "Fixture", "run_dir": tmp_path, "timeout": 10}
    session = LocalSession(task, directory, context, [])
    calls = []
    outcome = {"code": 1, "output": "fixture failure", "timeout": False}

    def run(argv, cwd, timeout):
        calls.append(argv)
        return {**outcome, "argv": argv, "seconds": len(calls)}

    monkeypatch.setattr(agents, "run", run)
    return SimpleNamespace(worker=LocalWorker(None), task=task, directory=directory, target=target,
                           context={**context, "session": session}, session=session, calls=calls, outcome=outcome)


def test_two_identical_failures_block_third_check(worker_env):
    assert invoke(worker_env, "run_check", index=0)["result"]["code"] == 1
    assert invoke(worker_env, "run_check", index=2)["result"]["code"] == 1
    assert worker_env.session.data["tool_failures"] == 0

    blocked = invoke(worker_env, "run_check", index=0)
    assert blocked["error"] and "reframe" in blocked["result"]["error"]
    assert worker_env.calls == [["fixture", "one"], ["fixture", "one"]]
    assert worker_env.session.data["tool_failures"] == 1


@pytest.mark.parametrize("interrupt", ["argv", "output", "code", "timeout", "success", "file", "generation"])
def test_failed_checks_need_same_failure_and_revision(worker_env, monkeypatch, interrupt):
    env = worker_env
    if interrupt == "file":
        # Exercise the actual revision detector without writing Git metadata.
        marker = env.directory / ".git"
        exists = Path.exists
        monkeypatch.setattr(Path, "exists", lambda path: path == marker or exists(path))
        monkeypatch.setattr(evaluation, "git_bytes", lambda directory, *args: {
            "rev-parse": b"fixture-head", "ls-files": b"owned.txt\0"}[args[0]])

    assert not invoke(env, "run_check", index=0)["result"].get("reframe_required")
    index = 0
    if interrupt == "argv":
        index = 1
    elif interrupt == "output":
        env.outcome["output"] = "different diagnostic"
    elif interrupt == "code":
        env.outcome["code"] = 2
    elif interrupt == "timeout":
        env.outcome["timeout"] = True
    elif interrupt == "success":
        env.outcome["code"] = 0
    elif interrupt == "file":
        env.target.write_text("external change, not observed by a read tool", encoding="utf-8")
    elif interrupt == "generation":
        assert not invoke(env, "write_file", path="owned.txt", content="original")["error"]

    assert not invoke(env, "run_check", index=index)["result"].get("reframe_required")
    if interrupt == "success":
        env.outcome["code"] = 1
        assert not invoke(env, "run_check", index=index)["result"].get("reframe_required")
    assert invoke(env, "run_check", index=index)["result"]["reframe_required"]
    assert env.session.data["tool_failures"] == 0


@pytest.mark.parametrize(("tool", "args"), [
    ("run_check", {"index": 1}),
    ("write_file", {"path": "owned.txt", "content": "overwritten"}),
    ("edit_file", {"path": "owned.txt", "old_text": "original", "new_text": "overwritten"}),
    ("save_progress", {"done": "none", "next_step": "none"}),
    ("modern_web_guidance", {"action": "search", "query": "fixture only"}),
    ("cli_anything_catalog", {"action": "list"}),
    ("unknown_tool", {}),
])
def test_gate_rejects_before_dispatch_or_tool_intent(worker_env, monkeypatch, tool, args):
    env = worker_env
    fail_twice(env)
    journal = env.session.root / "journal.jsonl"
    lines_before = len(journal.read_text(encoding="utf-8").splitlines())
    monkeypatch.setattr(env.worker, "dispatch", lambda *a: pytest.fail("blocked call reached dispatch"))

    event = invoke(env, tool, **args)

    assert event["error"] and "reframe" in event["result"]["error"]
    entries = [json.loads(line) for line in journal.read_text(encoding="utf-8").splitlines()[lines_before:]]
    assert [entry["phase"] for entry in entries] == ["result"]
    assert env.target.read_text(encoding="utf-8") == "original"
    assert env.session.data["generation"] == 0 and env.session.data["notes"] == {}


def test_read_only_allowlist_keeps_existing_handlers(worker_env, tmp_path, monkeypatch):
    env = worker_env
    env.task["skills"] = ["fixture-skill"]
    env.context["skills_root"] = tmp_path / "skills"
    skill = env.context["skills_root"] / "fixture-skill" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("skill fixture", encoding="utf-8")
    monkeypatch.setattr(process, "git", lambda directory, *args: "owned.txt")
    fail_twice(env)

    for tool, args, expected in (
        ("list_files", {}, "owned.txt"),
        ("read_file", {"path": "owned.txt"}, "original"),
        ("search_code", {"query": "original"}, "original"),
        ("read_skill", {"name": "fixture-skill", "path": "SKILL.md"}, "skill fixture"),
        ("read_context", {"document": "spec"}, "Fixture"),
    ):
        event = invoke(env, tool, **args)
        assert not event["error"] and expected in json.dumps(event["result"]), event
    assert invoke(env, "run_check", index=0)["error"]


@pytest.mark.parametrize("invalid", ["missing", "extra", None, False, [], "", " \t ", "x\ny", "x\u2028y", "界" * 241])
def test_invalid_reframe_does_not_clear_gate(worker_env, invalid):
    env = worker_env
    fail_twice(env)
    args = dict(REFRAME)
    if invalid == "missing":
        args.pop("observed_fact")
    elif invalid == "extra":
        args["extra"] = "not allowed"
    else:
        args["observed_fact"] = invalid
    assert invoke(env, "reframe", **args)["error"]
    assert invoke(env, "run_check", index=0)["error"]
    assert len(env.calls) == 2


def test_reframe_rejects_duplicate_fields_in_tool_json(worker_env):
    env = worker_env
    fail_twice(env)
    duplicate = call("reframe", **REFRAME)
    duplicate["function"]["arguments"] = '{"observed_fact": "duplicate", ' + json.dumps(REFRAME)[1:]
    env.session.data["pending"].append(duplicate)
    env.worker.execute_pending(env.task, env.directory, env.context, env.session, lambda: None)
    assert env.session.data["events"][-1]["error"]
    assert invoke(env, "run_check", index=0)["error"]


def test_reframe_requires_a_fresh_model_turn_for_follow_up_tools(worker_env):
    env = worker_env
    fail_twice(env)
    env.session.data["pending"].extend([call("reframe", **REFRAME), call("run_check", index=0)])

    env.worker.execute_pending(env.task, env.directory, env.context, env.session, lambda: None)

    assert len(env.calls) == 2
    assert not env.session.reframe_required
    assert env.session.data["events"][-2]["result"] == {"saved": True}
    assert env.session.data["events"][-1]["error"]
    assert "fresh model turn" in env.session.data["events"][-1]["result"]["error"]


def test_reframe_content_is_not_persisted_in_state_or_journal(worker_env, monkeypatch):
    env = worker_env
    marker = "SYNTHETIC_REFRAME_CANARY_DO_NOT_PERSIST"
    proposal = {key: f"{marker} {value}" for key, value in REFRAME.items()}
    fail_twice(env)

    def interrupt(*args):
        raise InterruptedError("fixture stopped after the durable reframe commit")

    with monkeypatch.context() as patch:
        patch.setattr(env.session, "finish_tool", interrupt)
        with pytest.raises(InterruptedError):
            invoke(env, "reframe", **proposal)

    state = env.session.path.read_text(encoding="utf-8")
    journal = (env.session.root / "journal.jsonl").read_text(encoding="utf-8")
    checkpoint = (env.session.root / "CHECKPOINT.md").read_text(encoding="utf-8")
    assert marker not in state + journal + checkpoint
    assert '"accepted_sha256"' in state
    stored = json.loads(state)
    assert stored["pending"][0]["function"]["arguments"] == sessions.REDACTED_REFRAME_ARGUMENTS
    assert stored["inflight"]["call"]["function"]["arguments"] == sessions.REDACTED_REFRAME_ARGUMENTS
    rows = [json.loads(line) for line in journal.splitlines()]
    intent = next(row["call"] for row in rows
                  if row["phase"] == "intent" and row["call"]["function"]["name"] == "reframe")
    assert intent["function"]["arguments"] == sessions.REDACTED_REFRAME_ARGUMENTS

    resume(env)
    env.worker.execute_pending(env.task, env.directory, env.context, env.session, lambda: None)
    assert env.session.data["events"][-1]["result"] == {"saved": True, "recovered": True}
    assert marker not in env.session.path.read_text(encoding="utf-8")


def test_reframe_resumes_both_sides_and_starts_a_new_cycle(worker_env):
    env = worker_env
    assert not invoke(env, "run_check", index=0)["result"].get("reframe_required")
    resume(env)
    assert invoke(env, "run_check", index=0)["result"]["reframe_required"]
    resume(env)
    env.session.rollover([], "fixture context change")
    assert invoke(env, "run_check", index=1)["error"]

    schema = next(tool["function"]["parameters"] for tool in agents.tools_for(env.task)
                  if tool["function"]["name"] == "reframe")
    assert set(schema["required"]) == set(REFRAME) and not schema["additionalProperties"]
    assert {limits["maxLength"] for limits in schema["properties"].values()} == {240}
    assert invoke(env, "reframe", **{**REFRAME, "observed_fact": "界" * 240,
                                    "current_hypothesis": "x"})["result"] == {"saved": True}
    assert len(env.calls) == 2 and env.target.read_text(encoding="utf-8") == "original"
    resume(env)
    assert not invoke(env, "run_check", index=0)["result"].get("reframe_required")
    assert invoke(env, "run_check", index=0)["result"]["reframe_required"]


def test_failed_atomic_save_leaves_gate_in_memory_and_on_resume(worker_env, monkeypatch):
    env = worker_env
    fail_twice(env)
    save_json = sessions.save_json

    def fail_release(path, data):
        if path == env.session.path and not data.get("check_loop", {}).get("required"):
            raise OSError("fixture checkpoint write failed")
        return save_json(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(sessions, "save_json", fail_release)
        event = invoke(env, "reframe", **REFRAME)
        assert event["error"] and "checkpoint write failed" in event["result"]["error"]
        assert invoke(env, "run_check", index=0)["error"]
    resume(env)
    assert invoke(env, "run_check", index=0)["error"]
    assert len(env.calls) == 2
    assert not invoke(env, "reframe", **REFRAME)["error"]


def test_resume_after_reframe_commit_does_not_treat_replay_as_error(worker_env, monkeypatch):
    env = worker_env
    fail_twice(env)

    def interrupt(*args):
        raise InterruptedError("fixture stopped before result was recorded")

    with monkeypatch.context() as patch:
        patch.setattr(env.session, "finish_tool", interrupt)
        with pytest.raises(InterruptedError):
            invoke(env, "reframe", **REFRAME)

    resume(env)
    env.worker.execute_pending(env.task, env.directory, env.context, env.session, lambda: None)
    assert env.session.data["events"][-1]["result"] == {"saved": True, "recovered": True}
    assert env.session.data["tool_failures"] == 0
    assert not env.session.reframe_required
    assert not invoke(env, "run_check", index=0)["result"].get("reframe_required")
    assert len(env.calls) == 3


def test_model_cannot_finalize_while_reframe_is_required(worker_env):
    env = worker_env
    fail_twice(env)

    class Client:
        model = "fixture"
        turns = iter([
            {"content": "premature final text"},
            {"tool_calls": [call("reframe", **REFRAME)]},
            {"content": "final text after reframe"},
        ])

        def complete(self, messages, tools):
            return next(self.turns), {}

    result = LocalWorker(Client())(env.task, env.directory, env.context)
    assert result["summary"] == "final text after reframe"
    assert len(env.calls) == 2


def test_old_checkpoint_and_new_retry_have_no_gate(worker_env):
    env = worker_env
    # A legacy checkpoint may contain identical historical failures without an active gate.
    fail_twice(env)
    data = json.loads(env.session.path.read_text(encoding="utf-8"))
    del data["check_loop"]
    sessions.save_json(env.session.path, data)
    resume(env)
    assert not invoke(env, "run_check", index=0)["result"].get("reframe_required")
    assert invoke(env, "run_check", index=0)["result"]["reframe_required"]

    # The controller assigns an explicit retry a different attempt/checkpoint.
    previous = env.session.path
    resume(env, attempt=2)
    assert env.session.path != previous
    assert not invoke(env, "run_check", index=0)["result"].get("reframe_required")
    resume(env, attempt=1)
    assert invoke(env, "run_check", index=0)["error"]
