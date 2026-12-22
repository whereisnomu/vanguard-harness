import json
from types import SimpleNamespace

import pytest

from vanguard.agents import LocalWorker
from vanguard.sessions import Session, handoff_policy


def test_worker_deduplicates_visible_windows_and_reloads_changed_files(tmp_path):
    path = tmp_path / "sample.txt"
    path.write_text("first\n", encoding="utf-8")

    class Client:
        model = "fixture"
        calls = 0

        def complete(self, messages, tools=None):
            self.calls += 1
            if self.calls > 1:
                result = json.loads(messages[-1]["content"])
                if self.calls == 2:
                    assert result["content"] == "first\n"
                elif self.calls == 3:
                    assert result == {"already_in_context": True, "tool_call_id": "c1", "path": "sample.txt"}
                elif self.calls == 4:
                    assert result["content"] == "first\n"
                    path.write_text("second\n", encoding="utf-8")
                else:
                    assert result["content"] == "second\n"
                    return {"role": "assistant", "content": "Done"}, {}
            args = {"path": "sample.txt", "repeat": self.calls == 3}
            return {"role": "assistant", "tool_calls": [{"id": f"c{self.calls}", "function": {
                "name": "read_file", "arguments": json.dumps(args)}}]}, {}

    result = LocalWorker(Client())({"id": "task", "paths": ["sample.txt"], "checks": []}, tmp_path,
                                   {"spec": "Read file", "run_dir": str(tmp_path), "timeout": 3})
    assert result["summary"] == "Done"


def test_archived_context_can_be_read_without_restoring_workspace(tmp_path):
    windows = tmp_path / "windows"
    windows.mkdir()
    (windows / "000001.json").write_text('[{"content":"previous decision"}]', encoding="utf-8")
    session = SimpleNamespace(root=tmp_path, data={"session": 2}, reframe_required=False)
    worker = LocalWorker(None)
    result = worker.dispatch("read_context", {"document": "window", "window": 1}, {}, tmp_path,
                             {"session": session})
    assert "previous decision" in result["content"]
    with pytest.raises(ValueError, match="archived"):
        worker.dispatch("read_context", {"document": "window", "window": 2}, {}, tmp_path, {"session": session})


def test_handoff_limits_keep_notes_and_report_omissions(tmp_path):
    task = {"id": "task", "title": "Task", "paths": ["file"]}
    context = {"spec": "Spec", "run_dir": str(tmp_path),
               "handoff_policy": {"recent_actions": 0, "recent_failures": 0, "observed_files": 0}}
    session = Session(task, tmp_path, context, [])
    session.data["notes"] = {"decisions": ["Keep decision"]}
    session.data["files"] = {"file": "hash"}
    session.data["events"] = [{"tool": "read_file", "error": True, "result": "failure", "args": {}}]
    handoff = session.handoff()
    assert handoff["notes"]["decisions"] == ["Keep decision"]
    assert handoff["recent_actions"] == handoff["recent_failures"] == []
    assert handoff["omitted"] == {"actions": 1, "failures": 1, "files": 1}
    with pytest.raises(ValueError):
        handoff_policy({"recent_actions": 1000})
