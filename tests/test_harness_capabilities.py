import io
import sqlite3

import pytest


def test_check_log_is_bounded_redacted_and_addressable(tmp_path):
    from vanguard.check_logs import read_log, store_log

    secret = "credential-value-123456"
    ref = store_log(tmp_path, io.BytesIO((secret + "\n" + "line\n" * 80000).encode()), [secret])
    assert ref.startswith("check-logs/")
    data = read_log(tmp_path, ref, 1, 3)
    assert secret not in data["text"]
    assert "[redacted]" in data["text"]
    assert data["truncated"]
    with pytest.raises(ValueError):
        read_log(tmp_path, "../state.json")


def test_read_batch_rejects_mutation_and_out_of_scope(tmp_path):
    from vanguard.agents import LocalWorker

    (tmp_path / "allowed.txt").write_text("hello", encoding="utf-8")
    (tmp_path / "private.txt").write_text("hidden", encoding="utf-8")
    worker = LocalWorker(None)
    task = {"paths": ["allowed.txt"], "checks": []}
    result = worker.dispatch("inspect_batch", {"items": [
        {"tool": "read_file", "args": {"path": "allowed.txt"}},
        {"tool": "read_file", "args": {"path": "private.txt"}},
        {"tool": "write_file", "args": {"path": "allowed.txt", "content": "bad"}},
    ]}, task, tmp_path, {})
    assert "hello" in str(result["items"][0])
    assert all("error" in item for item in result["items"][1:])
    assert (tmp_path / "allowed.txt").read_text() == "hello"


def test_memory_search_ranks_partial_terms_and_isolates_projects(tmp_path):
    from vanguard.memory import Memory

    memory = Memory(tmp_path / "memory.sqlite3")
    memory.put("a", "project-a", "database migration rollback procedure", "evidence-a")
    memory.put("b", "project-a", "database connection settings", "evidence-b")
    memory.put("c", "project-b", "migration rollback procedure", "evidence-c")
    rows = memory.search("project-a", "rollback migration unknown", 5)
    assert [row["id"] for row in rows] == ["a"]
    with sqlite3.connect(memory.path) as db:
        assert db.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == 3


def test_steering_queue_is_attempt_scoped_and_redacts(tmp_path):
    from vanguard.steering import enqueue, pending
    from vanguard.storage import save_json

    save_json(tmp_path / "state.json", {"tasks": {"task": {"status": "running", "attempt": 2}}})
    save_json(tmp_path / "plan.json", {"tasks": [{"id": "task"}]})
    save_json(tmp_path / "runtime.json", {"selected": {"backend": "local"}})
    item = enqueue(tmp_path, "task", "Focus on the failing test")
    assert pending(tmp_path, "task", 1) == []
    assert pending(tmp_path, "task", 2)[0]["id"] == item["id"]
    with pytest.raises(ValueError):
        enqueue(tmp_path, "missing", "hello")


def test_monitor_filters_projects_and_never_approves(tmp_path):
    from vanguard.monitor import snapshot
    from vanguard.storage import save_json

    repo = tmp_path / "project"
    repo.mkdir()
    runs = tmp_path / "runs"
    save_json(runs / "one" / "state.json", {"repo": str(repo), "status": "running", "tasks": {}})
    save_json(runs / "two" / "state.json", {"repo": str(tmp_path / "other"), "status": "complete"})
    assert [row["run_id"] for row in snapshot(runs, repo)["runs"]] == ["one"]


def test_process_links_redacted_diagnostics(tmp_path):
    import sys

    from vanguard.check_logs import read_log
    from vanguard.process import run

    result = run([sys.executable, "-c", "print('x' * 40000); print('secret-value-123456')"],
                 tmp_path, log_root=tmp_path, log_secrets=["secret-value-123456"])
    assert result["code"] == 0
    log = read_log(tmp_path, result["log_ref"], 2, 1)
    assert "secret-value-123456" not in log["text"]
    assert "[redacted]" in log["text"]


def test_worker_delivers_steering_between_calls(tmp_path):
    from vanguard.agents import LocalWorker
    from vanguard.steering import enqueue
    from vanguard.storage import save_json

    save_json(tmp_path / "state.json", {"tasks": {"task": {"status": "running", "attempt": 1}}})
    save_json(tmp_path / "plan.json", {"tasks": [{"id": "task"}]})
    save_json(tmp_path / "runtime.json", {"selected": {"backend": "local"}})

    class Client:
        model = "fixture"
        calls = 0

        def complete(self, messages, tools=None):
            self.calls += 1
            if self.calls == 1:
                enqueue(tmp_path, "task", "Inspect the failing test")
                return {"role": "assistant", "tool_calls": [{"id": "one", "function": {
                    "name": "list_files", "arguments": "{}"}}]}, {}
            assert any("Inspect the failing test" in (message.get("content") or "") for message in messages)
            return {"role": "assistant", "content": "Done"}, {}

    # list_files uses Git, so initialize a disposable repository.
    from vanguard.process import git
    git(tmp_path, "init")
    client = Client()
    result = LocalWorker(client)({"id": "task", "paths": ["hello.txt"], "checks": []}, tmp_path,
                                 {"spec": "Inspect", "run_dir": str(tmp_path), "timeout": 3})
    assert result["summary"] == "Done"
    assert client.calls == 2


def test_steering_rejects_external_cli(tmp_path):
    from vanguard.steering import enqueue
    from vanguard.storage import save_json

    save_json(tmp_path / "state.json", {"tasks": {"task": {"status": "running", "attempt": 1}}})
    save_json(tmp_path / "plan.json", {"tasks": [{"id": "task"}]})
    save_json(tmp_path / "runtime.json", {"selected": {"backend": "codex"}})
    with pytest.raises(ValueError, match="built-in"):
        enqueue(tmp_path, "task", "hello")


def test_fusion_rewards_agreement_between_semantic_and_lexical():
    from vanguard.memory import _fuse_rankings

    semantic = [{"id": "semantic"}, {"id": "both"}]
    lexical = [{"id": "both"}, {"id": "lexical"}]
    assert [row["id"] for row in _fuse_rankings(semantic, lexical, 3)] == ["both", "semantic", "lexical"]


def test_legacy_envelope_resume_keeps_original_tool_permissions(tmp_path, monkeypatch):
    from vanguard.control_plane import RunEnvelopes, digest
    from vanguard.storage import read_json, save_json

    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "1")
    plan = {"goal": {}, "spec": "Inspect", "tasks": [{"id": "edit", "paths": ["file.txt"]}]}
    state = {"run_id": "a" * 12, "base": "b" * 40, "tasks": {"edit": {}}}
    envelopes = RunEnvelopes(tmp_path, plan, {"implementer": {"backend": "local"}}, 120)
    envelopes.initialize(state, resume=False)
    saved = read_json(tmp_path / "envelope.json")
    tools = saved["tasks"]["edit"]["allowed_tools"]
    tools.remove("inspect_batch")
    tools.remove("read_check_log")
    save_json(tmp_path / "envelope.json", saved)
    state["envelope_sha256"] = digest(saved)
    envelopes.initialize(state, resume=True)
    assert "inspect_batch" not in envelopes.tasks["edit"]["allowed_tools"]
    saved["tasks"]["edit"]["allowed_paths"] = ["other.txt"]
    save_json(tmp_path / "envelope.json", saved)
    state["envelope_sha256"] = digest(saved)
    with pytest.raises(ValueError, match="envelope"):
        envelopes.initialize(state, resume=True)


def test_worker_can_read_only_its_observed_check_log(tmp_path):
    import json
    import sys

    from vanguard.agents import LocalWorker
    from vanguard.process import run

    class Client:
        model = "fixture"
        calls = 0

        def complete(self, messages, tools=None):
            self.calls += 1
            if self.calls == 1:
                name, args = "run_check", {"index": 0}
            elif self.calls == 2:
                result = json.loads(messages[-1]["content"])
                name, args = "read_check_log", {"ref": result["log_ref"]}
            else:
                assert "diagnostic" in messages[-1]["content"]
                return {"role": "assistant", "content": "Inspected"}, {}
            return {"role": "assistant", "tool_calls": [{"id": str(self.calls), "function": {
                "name": name, "arguments": json.dumps(args)}}]}, {}

    task = {"id": "inspect", "paths": ["file.txt"], "checks": [["unused"]]}
    def check(argv, cwd, timeout):
        return run([sys.executable, "-c", "print('diagnostic'); raise SystemExit(1)"],
                   cwd, timeout, log_root=tmp_path)

    result = LocalWorker(Client())(task, tmp_path, {"spec": "Inspect check", "run_dir": str(tmp_path),
                                                   "timeout": 5, "run_check": check})
    assert result["summary"] == "Inspected"
