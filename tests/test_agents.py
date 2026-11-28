import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from vanguard.agents import ChatClient, LocalWorker, project_path, read_window
from vanguard.memory import Memory
from vanguard.process import git


def test_real_http_tool_roundtrip_with_fake_model(tmp_path):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send({"data": [{"id": "synthetic-test-model"}]})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(body)
            if len(requests) == 1:
                message = {"role": "assistant", "content": None, "tool_calls": [{
                    "id": "write-1", "type": "function", "function": {"name": "write_file", "arguments":
                    json.dumps({"path": "hello.txt", "content": "Hello"})}}]}
            else:
                assert body["messages"][-1]["role"] == "tool"
                assert json.loads(body["messages"][-1]["content"])["written"] == "hello.txt"
                message = {"role": "assistant", "content": "Created the file."}
            self.send({"choices": [{"message": message, "finish_reason": "stop"}],
                       "usage": {"prompt_tokens": 20, "completion_tokens": 5, "total_tokens": 25}})

        def send(self, body):
            data = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = ChatClient(f"http://127.0.0.1:{server.server_port}/v1", timeout=3)
        worker = LocalWorker(client)
        task = {"id": "hello", "paths": ["hello.txt"], "checks": []}
        context = {"spec": "Create hello.txt containing Hello", "run_dir": str(tmp_path), "timeout": 3}
        result = worker(task, tmp_path, context)
        assert (tmp_path / "hello.txt").read_text() == "Hello"
        assert result["turns"] == 2
        assert len(result["usage_by_call"]) == 2
        assert result["model"] == "synthetic-test-model"
        trace = json.loads((tmp_path / "evidence/agent-hello-1.json").read_text())
        assert len(trace["usage_by_call"]) == 2
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_local_worker_cannot_execute_arbitrary_shell_or_write_elsewhere(tmp_path):
    worker = LocalWorker(None)
    task = {"paths": ["allowed.txt"], "checks": [["{python}", "-c", "print('ok')"]]}
    with pytest.raises(ValueError, match="scope"):
        worker.dispatch("write_file", {"path": "outside.txt", "content": "x"}, task, tmp_path, {})
    with pytest.raises(ValueError, match="Unknown tool"):
        worker.dispatch("shell", {"command": "whoami"}, task, tmp_path, {})
    with pytest.raises(ValueError):
        worker.dispatch("run_check", {"index": -1}, task, tmp_path, {})
    with pytest.raises(ValueError):
        project_path(tmp_path, ".env")


def test_read_window_limits_model_input(tmp_path):
    path = tmp_path / "large.txt"
    path.write_text("".join(f"line {i}\n" for i in range(1, 1001)), encoding="utf-8")
    window = read_window(path, 500, 3)
    assert window["content"] == "line 500\nline 501\nline 502\n"
    assert window["more"] is True
    with pytest.raises(ValueError):
        read_window(path, -1, 3)


def test_memory_is_project_scoped_and_requires_evidence(tmp_path):
    m = Memory(tmp_path / "memory.db")
    m.put("one", "project-a", "Verified endpoint returns 200", "run-a/evidence.json")
    m.put("two", "project-b", "Verified endpoint returns 404", "run-b/evidence.json")
    assert len(m.search("project-a", "endpoint")) == 1
    assert m.search("project-a", "404") == []
    assert m.search("project-a", "%") == []
    with pytest.raises(ValueError):
        m.put("three", "project-a", "Unverified claim", "")


def test_memory_retrieval_accepts_reordered_contextual_cues(tmp_path):
    m = Memory(tmp_path / "memory.db")
    m.put("one", "project-a", "Health endpoint returns 200 after the migration check",
          "run-a/evidence.json")

    results = m.search("project-a", "migration health endpoint")

    assert [item["id"] for item in results] == ["one"]


def test_missing_final_text_after_a_real_check_defers_to_outer_verification(tmp_path):
    class Client:
        model = "synthetic"
        calls = 0
        def complete(self, messages, tools=None):
            self.calls += 1
            if self.calls == 1:
                return {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "function": {
                    "name": "run_check", "arguments": '{"index": 0}'}}]}, {}
            return {"role": "assistant", "content": ""}, {}
    task = {"id": "check", "paths": ["hello.txt"], "checks": [["{python}", "-c", "print('ok')"]]}
    result = LocalWorker(Client())(task, tmp_path, {"spec": "Check existing behavior", "run_dir": str(tmp_path),
                                                  "timeout": 3})
    assert result["auto_finalized_on_checks"] is True


def test_empty_first_completion_is_not_a_result(tmp_path):
    class Client:
        model = "synthetic"
        def complete(self, messages, tools=None):
            return {"role": "assistant", "content": ""}, {}
    with pytest.raises(RuntimeError, match="Empty model completion"):
        LocalWorker(Client())({"id": "empty", "paths": ["hello.txt"]}, tmp_path,
                              {"spec": "Create hello", "run_dir": str(tmp_path), "timeout": 3})


def test_whitespace_feedback_reaches_worker_before_final_acceptance(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    (repo / "hello.py").write_text("pass\n", encoding="utf-8")
    git(repo, "add", "hello.py")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@localhost", "commit", "-m", "initial")
    class Client:
        model = "synthetic"
        calls = 0
        def complete(self, messages, tools=None):
            self.calls += 1
            if self.calls in (1, 3):
                if self.calls == 3:
                    assert "trailing whitespace" in messages[-1]["content"]
                content = "print('hello')   \n" if self.calls == 1 else "print('hello')\n"
                return {"role": "assistant", "content": None, "tool_calls": [{"id": str(self.calls),
                    "function": {"name": "write_file", "arguments": json.dumps({
                        "path": "hello.py", "content": content})}}]}, {}
            return {"role": "assistant", "content": "Done"}, {}
    result = LocalWorker(Client())({"id": "hello", "paths": ["hello.py"]}, repo,
                                   {"spec": "Print hello", "run_dir": str(tmp_path), "timeout": 3})
    assert (repo / "hello.py").read_text() == "print('hello')\n"
    assert result["turns"] == 4


def test_fragment_edit_preserves_bom_crlf_and_unseen_content(tmp_path):
    path = tmp_path / "large.py"
    original = b'\xef\xbb\xbf# header\r\nvalue = 1\r\n# unchanged\r\n'
    path.write_bytes(original)
    LocalWorker(None).dispatch("edit_file", {"path": "large.py", "old_text": "value = 1\n",
                                            "new_text": "value = 2\n"},
                               {"paths": ["large.py"]}, tmp_path, {})
    assert path.read_bytes() == b'\xef\xbb\xbf# header\r\nvalue = 2\r\n# unchanged\r\n'


def test_large_file_can_be_edited_by_one_fragment_without_rewriting_it(tmp_path):
    path = tmp_path / "large.txt"
    lines = [f"line {i:04d}: " + "x" * 70 + "\n" for i in range(2000)]
    path.write_text("".join(lines), encoding="utf-8")
    worker, task = LocalWorker(None), {"paths": ["large.txt"]}
    worker.dispatch("edit_file", {"path": "large.txt", "old_text": lines[700],
                                  "new_text": "line 0700: corrected\n"}, task, tmp_path, {})
    actual = path.read_text().splitlines()
    assert actual[700] == "line 0700: corrected"
    assert actual[:700] == [s.rstrip("\n") for s in lines[:700]]
    assert actual[701:] == [s.rstrip("\n") for s in lines[701:]]
    with pytest.raises(ValueError, match="edit_file"):
        worker.dispatch("write_file", {"path": "large.txt", "content": "partial"}, task, tmp_path, {})


def test_oversized_single_line_is_readable_in_columns_without_data_loss(tmp_path):
    path = tmp_path / "minified.txt"
    text = "ж" * 10000 + "\n"
    path.write_text(text, encoding="utf-8")
    first = read_window(path)
    assert first["more"]
    second = read_window(path, first["next_line"], 1, first["next_column"])
    assert first["content"] + second["content"] == text
