"""Behavior at the persistent worker/worktree boundary, with deterministic model replies."""
import json
from pathlib import Path

import pytest

from vanguard.agents import LocalWorker
from vanguard.process import git
from vanguard.runner import Orchestrator


def call(name, **args):
    return {"role": "assistant", "content": None, "tool_calls": [
        {"id": name, "function": {"name": name, "arguments": json.dumps(args)}}]}


def make_project(tmp_path):
    repo = tmp_path / "project"
    repo.mkdir()
    (repo / "README.md").write_text("User project\n", encoding="utf-8")
    git(repo, "init", "-b", "main")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@localhost", "commit", "-m", "initial")
    return repo


def plan():
    return {"version": 1, "name": "Persistent artifact", "spec": "Create result.txt with the word ready.",
            "tasks": [{"id": "artifact", "title": "Produce artifact", "prompt": "Create result.txt containing ready.",
                       "paths": ["result.txt"], "checks": [["{python}", "-c",
                       "from pathlib import Path; assert Path('result.txt').read_text() == 'ready'"]],
                       "red": {"check": 0, "contains": "FileNotFoundError"}}],
            "integration_checks": [["{python}", "-c",
                                    "from pathlib import Path; assert Path('result.txt').read_text() == 'ready'"]]}


def test_one_task_survives_fresh_contexts_without_losing_its_files(tmp_path):
    class Client:
        model = "synthetic"
        max_tokens = 100
        replies = 0
        def complete(self, messages, tools=None):
            self.replies += 1
            if self.replies == 1:
                return call("write_file", path="result.txt", content="ready"), {}
            if self.replies == 2:
                return call("save_progress", done="Artifact created", next_step="Run check 0", decisions=[],
                            open_questions=[]), {}
            if self.replies == 3:
                text = json.dumps(messages, ensure_ascii=False)
                assert "Artifact created" in text and "Run check 0" in text
                assert "result.txt" in text
                return call("run_check", index=0), {}
            return {"role": "assistant", "content": "Verified"}, {}
    repo = make_project(tmp_path)
    worker = LocalWorker(Client(), max_turns=2, max_sessions=4)
    run_dir = tmp_path / "run"
    result = Orchestrator(repo, plan(), run_dir, worker=worker).execute()
    assert result["status"] == "complete"
    assert result["tasks"]["artifact"]["worker"]["context_sessions"] >= 2
    assert (Path(result["integration_path"]) / "result.txt").read_text() == "ready"
    assert not (repo / "result.txt").exists()


@pytest.mark.parametrize(("classified", "policy"), [(False, False), (True, False), (True, True)])
def test_resume_keeps_attempt_worktree_and_completed_red(tmp_path, monkeypatch, classified, policy):
    if policy:
        monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "1")
    class First:
        model = "synthetic"
        max_tokens = 100
        def complete(self, messages, tools=None):
            return call("write_file", path="result.txt", content="ready"), {}
    repo, run_dir = make_project(tmp_path), tmp_path / "run"
    submitted = plan()
    decision = {"intent": "implement", "domain": "files", "rationale": "Create requested artifact",
                "confidence": 0.9, "tools": [], "unavailable": []}
    if classified:
        submitted["tasks"][0]["classification"] = decision
    first = Orchestrator(repo, submitted, run_dir,
                         worker=LocalWorker(First(), max_turns=1, max_sessions=1)).execute()
    assert first["status"] == "paused"
    original = first["tasks"]["artifact"]
    class Second:
        model = "synthetic"
        max_tokens = 100
        calls = 0
        def complete(self, messages, tools=None):
            self.calls += 1
            if self.calls == 1:
                assert (Path(original["path"]) / "result.txt").read_text() == "ready"
                return call("run_check", index=0), {}
            return {"role": "assistant", "content": "Verified after restart"}, {}
    final = Orchestrator(repo, submitted, run_dir, resume=True,
                         worker=LocalWorker(Second())).execute()
    assert final["status"] == "complete"
    assert final["tasks"]["artifact"]["path"] == original["path"]
    assert final["tasks"]["artifact"]["attempt"] == 1
    assert final["tasks"]["artifact"]["red"]["code"] != 0
    manifest = json.loads((run_dir / "evaluation/artifact/1.json").read_text())
    if classified:
        expected = {"classification": decision, "skills": [], "backend": "local"}
        assert original.get("route") == expected
        assert final["tasks"]["artifact"]["route"] == manifest["route"] == expected
        trace = json.loads((run_dir / "evidence/agent-artifact-1.json").read_text())
        assert [event["tool"] for event in trace["tools"]] == ["write_file", "run_check"]
    else:
        assert "route" not in manifest


def test_completed_atomic_write_is_reconciled_after_process_interruption(tmp_path):
    class Client:
        model, max_tokens = "synthetic", 100
        def complete(self, messages, tools=None):
            return call("write_file", path="result.txt", content="ready"), {}
    class Interrupted(LocalWorker):
        def dispatch(self, name, args, task, directory, context):
            result = super().dispatch(name, args, task, directory, context)
            if name == "write_file":
                raise SystemExit("simulated process interruption after file replace")
            return result
    repo, run_dir = make_project(tmp_path), tmp_path / "run"
    with pytest.raises(SystemExit):
        Orchestrator(repo, plan(), run_dir, worker=Interrupted(Client())).execute()
    class ResumedClient:
        model, max_tokens = "synthetic", 100
        replies = 0
        def complete(self, messages, tools=None):
            self.replies += 1
            if self.replies == 1:
                assert json.loads(messages[-1]["content"])["recovered"] is True
                return call("run_check", index=0), {}
            return {"role": "assistant", "content": "Done"}, {}
    class NoRepeatedWrite(LocalWorker):
        def dispatch(self, name, args, task, directory, context):
            assert name != "write_file"
            return super().dispatch(name, args, task, directory, context)
    final = Orchestrator(repo, plan(), run_dir, resume=True, worker=NoRepeatedWrite(ResumedClient())).execute()
    assert final["status"] == "complete"
    assert final["tasks"]["artifact"]["attempt"] == 1


def test_unknown_outcome_of_interrupted_check_is_not_repeated(tmp_path):
    class Client:
        model, max_tokens = "synthetic", 100
        replies = 0
        def complete(self, messages, tools=None):
            self.replies += 1
            return (call("write_file", path="result.txt", content="ready") if self.replies == 1
                    else call("run_check", index=0)), {}
    class Interrupted(LocalWorker):
        def dispatch(self, name, args, task, directory, context):
            result = super().dispatch(name, args, task, directory, context)
            if name == "run_check":
                (directory / "counter.txt").write_text("executed once", encoding="utf-8")
                raise SystemExit("simulated interruption after check")
            return result
    repo, run_dir = make_project(tmp_path), tmp_path / "run"
    p = plan()
    p["tasks"][0]["paths"].append("counter.txt")
    with pytest.raises(SystemExit):
        Orchestrator(repo, p, run_dir, worker=Interrupted(Client())).execute()
    class NeverCalled:
        def complete(self, messages, tools=None):
            raise AssertionError("Model/check must not be called before ambiguous outcome is resolved")
    final = Orchestrator(repo, p, run_dir, resume=True, worker=LocalWorker(NeverCalled())).execute()
    assert final["status"] == "failed"
    assert "unknown outcome" in final["tasks"]["artifact"]["error"]
    assert (Path(final["tasks"]["artifact"]["path"]) / "counter.txt").read_text() == "executed once"


def test_external_edit_is_preserved_and_blocks_automatic_resume(tmp_path):
    class First:
        model, max_tokens = "synthetic", 100
        def complete(self, messages, tools=None):
            return call("write_file", path="result.txt", content="ready"), {}
    repo, run_dir = make_project(tmp_path), tmp_path / "run"
    first = Orchestrator(repo, plan(), run_dir, worker=LocalWorker(First(), max_turns=1, max_sessions=1)).execute()
    path = Path(first["tasks"]["artifact"]["path"]) / "result.txt"
    path.write_text("user edit", encoding="utf-8")
    final = Orchestrator(repo, plan(), run_dir, worker=LocalWorker(First()), resume=True).execute()
    assert final["status"] == "failed"
    assert "Checkpoint conflict" in final["tasks"]["artifact"]["error"]
    assert path.read_text() == "user edit"


def test_repeated_contexts_without_progress_pause_with_a_bound(tmp_path):
    class Stuck:
        model, max_tokens = "synthetic", 100
        replies = 0
        def complete(self, messages, tools=None):
            self.replies += 1
            return call("list_files"), {}
    repo, run_dir, client = make_project(tmp_path), tmp_path / "run", Stuck()
    result = Orchestrator(repo, plan(), run_dir,
                          worker=LocalWorker(client, max_turns=1, max_sessions=20)).execute()
    assert result["status"] == "paused"
    assert "No observed progress" in result["tasks"]["artifact"]["error"]
    assert client.replies <= 3


def test_changing_only_progress_notes_is_not_observable_progress(tmp_path):
    class Stuck:
        model, max_tokens = "synthetic", 100
        replies = 0
        def complete(self, messages, tools=None):
            self.replies += 1
            return call("save_progress", done=f"Thinking {self.replies}", next_step="Keep thinking"), {}
    repo, run_dir, client = make_project(tmp_path), tmp_path / "run", Stuck()
    result = Orchestrator(repo, plan(), run_dir,
                          worker=LocalWorker(client, max_turns=1, max_sessions=10)).execute()
    assert result["status"] == "paused"
    assert "No observed progress" in result["tasks"]["artifact"]["error"]
    assert client.replies <= 3


def test_scope_failures_are_explicit_in_the_next_context_handoff(tmp_path):
    class Client:
        model, max_tokens = "synthetic", 100
        replies = 0
        def complete(self, messages, tools=None):
            self.replies += 1
            if self.replies == 1:
                return call("write_file", path="README.md", content="outside scope"), {}
            if self.replies == 2:
                handoff = json.loads(messages[-1]["content"].split("\n", 1)[1])
                assert handoff["assigned_task"]["writable_paths"] == ["result.txt"]
                failure = handoff["recent_failures"][-1]
                assert failure["args"]["path"] == "README.md"
                assert "outside the declared task scope" in failure["error"]
                return call("write_file", path="result.txt", content="ready"), {}
            if self.replies == 3:
                return call("run_check", index=0), {}
            return {"role": "assistant", "content": "Verified"}, {}

    repo, run_dir = make_project(tmp_path), tmp_path / "run"
    client = Client()
    result = Orchestrator(repo, plan(), run_dir,
                          worker=LocalWorker(client, max_turns=1, max_sessions=5)).execute()
    assert result["status"] == "complete"


def test_current_revision_passing_all_checks_finishes_without_spending_another_context(tmp_path):
    class Client:
        model, max_tokens = "synthetic", 100
        replies = 0
        def complete(self, messages, tools=None):
            self.replies += 1
            if self.replies == 1:
                return call("write_file", path="result.txt", content="ready"), {}
            if self.replies == 2:
                return call("run_check", index=0), {}
            raise AssertionError("A passing current revision should hand off to the outer acceptance gates")

    repo, run_dir = make_project(tmp_path), tmp_path / "run"
    client = Client()
    result = Orchestrator(repo, plan(), run_dir,
                          worker=LocalWorker(client, max_turns=4, max_sessions=2)).execute()
    assert result["status"] == "complete"
    assert client.replies == 2


def test_a_passing_check_before_a_later_edit_does_not_finalize_the_worker(tmp_path):
    class Client:
        model, max_tokens = "synthetic", 100
        calls = 0
        def complete(self, messages, tools=None):
            self.calls += 1
            if self.calls == 1:
                return {"role": "assistant", "content": None, "tool_calls": [
                    {"id": "write1", "function": {"name": "write_file", "arguments":
                     json.dumps({"path": "result.txt", "content": "ready"})}},
                    {"id": "check", "function": {"name": "run_check", "arguments": '{"index": 0}'}},
                    {"id": "write2", "function": {"name": "write_file", "arguments":
                     json.dumps({"path": "result.txt", "content": "wrong"})}},
                ]}, {}
            return {"role": "assistant", "content": "Done"}, {}

    repo, run_dir = make_project(tmp_path), tmp_path / "run"
    result = Orchestrator(repo, plan(), run_dir, worker=LocalWorker(Client())).execute()
    assert result["status"] == "failed"
    evidence = json.loads((run_dir / "evidence/artifact-1.json").read_text(encoding="utf-8"))
    assert not evidence["worker"].get("auto_finalized_on_checks", False)
    assert evidence["checks"][0]["code"] != 0
