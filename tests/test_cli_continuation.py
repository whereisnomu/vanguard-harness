import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from vanguard.cli import main
from vanguard.launcher import create_project


def test_cli_resume_restores_model_and_same_worktree_without_repeating_completed_work(tmp_path):
    class Handler(BaseHTTPRequestHandler):
        replies = 0
        def log_message(self, *args):
            pass
        def do_GET(self):
            if self.path == "/api/v1/models":
                self.send({"models": [{"key": "synthetic", "loaded_instances": [
                    {"id": "synthetic", "config": {"context_length": 16384}}]}]})
            else:
                self.send({"data": [{"id": "synthetic"}, {"id": "another-model"}]})
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert body["model"] == "synthetic"
            Handler.replies += 1
            if Handler.replies <= 2:
                name = "write_file" if Handler.replies == 1 else "run_check"
                args = {"path": "result.txt", "content": "ready"} if Handler.replies == 1 else {"index": 0}
                message = {"role": "assistant", "content": None, "tool_calls": [{"id": str(Handler.replies),
                    "function": {"name": name, "arguments": json.dumps(args)}}]}
            else:
                message = {"role": "assistant", "content": "Verified"}
            self.send({"choices": [{"finish_reason": "stop", "message": message}], "usage": {}})
        def send(self, value):
            data = json.dumps(value).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        cfg = tmp_path / "harness.toml"
        cfg.write_text(f'''default_profile = "lmstudio"
max_tokens = 100
[profiles.lmstudio]
backend = "local"
base_url = "http://127.0.0.1:{server.server_port}/v1"
''', encoding="utf-8")
        repo = create_project(tmp_path / "project")
        check = ["{python}", "-c", "from pathlib import Path; assert Path('result.txt').read_text()=='ready'"]
        plan = {"version": 1, "name": "Resume", "spec": "Create result.txt containing ready",
                "tasks": [{"id": "result", "title": "Result", "prompt": "Create and verify result.txt",
                           "paths": ["result.txt"], "checks": [check]}], "integration_checks": [check]}
        plan_path = tmp_path / "plan.json"
        plan_path.write_text(json.dumps(plan))
        run_dir = tmp_path / "run"
        prefix = ["--config", str(cfg)]
        assert main(prefix + ["run", str(plan_path), "--repo", str(repo), "--run-dir", str(run_dir),
                              "--model", "synthetic", "--max-turns", "1", "--max-sessions", "1"]) == 75
        state = json.loads((run_dir / "state.json").read_text())
        original = state["tasks"]["result"]["path"]
        assert main(prefix + ["resume", str(run_dir)]) == 0
        final = json.loads((run_dir / "state.json").read_text())
        assert final["tasks"]["result"]["path"] == original
        assert final["tasks"]["result"]["attempt"] == 1
        assert Handler.replies == 2
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
