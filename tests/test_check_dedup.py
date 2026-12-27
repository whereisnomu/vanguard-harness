"""Check reuse is verified through the public CLI and persisted controller evidence."""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
import threading


ROOT = Path(__file__).resolve().parents[1]
CLI_CODE = "from vanguard.cli import main; raise SystemExit(main())"


def _git_repo(path):
    path.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.email", "test@localhost"], cwd=path, check=True)
    (path / ".gitignore").write_text("*.pyc\n", encoding="utf-8")
    (path / "seed.txt").write_text("seed\n", encoding="utf-8")
    subprocess.run(["git", "add", "--", ".gitignore", "seed.txt"], cwd=path, check=True)
    subprocess.run(["git", "-c", "core.hooksPath=", "commit", "-m", "seed"],
                   cwd=path, check=True, capture_output=True)
    return path


def _toolchain_fingerprint():
    result = _cli("toolchain-fingerprint", "--json")
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["fingerprint"]


def _cli(*args, cwd=None, env=None):
    child_env = os.environ.copy()
    source_path = str(ROOT / "src")
    child_env["PYTHONPATH"] = source_path + os.pathsep + child_env.get("PYTHONPATH", "")
    if env:
        child_env.update(env)
    return subprocess.run([sys.executable, "-c", CLI_CODE, *map(str, args)],
                          cwd=cwd or ROOT, env=child_env, capture_output=True, text=True, check=False)


def _model_server():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            self._send({"data": [{"id": "synthetic-test-model"}], "models": []})

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            messages = request["messages"]
            if messages[-1]["role"] == "user":
                task_data, _ = json.JSONDecoder().raw_decode(messages[-1]["content"])
                task_data = task_data["task"]
                response = {"role": "assistant", "content": None, "tool_calls": [{
                    "id": f"write-{task_data['id']}", "type": "function",
                    "function": {"name": "write_file", "arguments": json.dumps({
                        "path": task_data["paths"][0], "content": "ok\n"})},
                }]}
                finish_reason = "tool_calls"
            else:
                response = {"role": "assistant", "content": "Done"}
                finish_reason = "stop"
            self._send({"choices": [{"message": response, "finish_reason": finish_reason}],
                        "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7}})

        def _send(self, body):
            data = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, f"http://127.0.0.1:{server.server_port}/v1"


def _plan(path, *, check, deduplicate=True, toolchain_pin=None, second_check=None):
    task_fields = {"checks": [check]}
    if deduplicate:
        task_fields["deduplicable_checks"] = [0]
    plan = {
        "version": 1,
        "name": "public check reuse contract",
        "spec": "Check reuse follows verified runtime and candidate identity.",
        "check_oracle_version": "test-oracle-v1" if deduplicate else None,
        "tasks": [
            {"id": task_id, "title": task_id, "prompt": "Write the declared marker.",
             "paths": [f"{task_id}.txt"], **task_fields}
            for task_id in ("one", "two")
        ],
        "integration_checks": [[sys.executable, "-c", "pass"]],
    }
    if second_check is not None:
        plan["tasks"][1]["checks"] = [second_check]
        if deduplicate:
            plan["tasks"][1]["deduplicable_checks"] = [0]
    if toolchain_pin is not None:
        plan["check_toolchain_fingerprint"] = toolchain_pin
    path.write_text(json.dumps(plan), encoding="utf-8")
    return path


def _run_plan(tmp_path, server_url, plan_path):
    config = tmp_path / "harness.toml"
    config.write_text(
        f'default_profile = "fake"\n\n[profiles.fake]\nbackend = "local"\n'
        f'base_url = "{server_url}"\nmodel = "synthetic-test-model"\n', encoding="utf-8")
    repo = _git_repo(tmp_path / "repo")
    run_dir = tmp_path / "run"
    result = _cli("--config", config, "run", plan_path, "--repo", repo, "--run-dir", run_dir,
                  "--profile", "fake", "--base-url", server_url, "--model", "synthetic-test-model")
    return result, run_dir


def _run_events(run_dir, task_id=None):
    path = run_dir / "evaluation" / (f"{task_id}/1.json" if task_id else "run.json")
    return json.loads(path.read_text(encoding="utf-8"))["events"]


def test_toolchain_fingerprint_cli_reports_verified_runtime_identity():
    first = _cli("toolchain-fingerprint", "--json")
    second = _cli("toolchain-fingerprint", "--json")

    assert first.returncode == second.returncode == 0
    identity = json.loads(first.stdout)
    assert identity["fingerprint"] == json.loads(second.stdout)["fingerprint"]
    assert identity["fingerprint"].startswith("sha256:")
    assert identity["executable"]["sha256"]
    assert identity["python_version"]
    assert identity["platform"]
    assert identity["distributions"]


def test_identical_cross_task_check_reuses_verified_controller_evidence(tmp_path):
    server, thread, url = _model_server()
    counter = tmp_path / "check-count.txt"
    check = [sys.executable, "-c",
             "from pathlib import Path; import sys; p=Path(sys.argv[1]); "
             "p.write_text((p.read_text() if p.exists() else '') + 'x')", str(counter)]
    plan = _plan(tmp_path / "plan.json", check=check, toolchain_pin=_toolchain_fingerprint())
    try:
        result, run_dir = _run_plan(tmp_path, url, plan)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["status"] == "complete"
    assert counter.read_text(encoding="utf-8") == "xxxx"
    task_events = _run_events(run_dir, "two")
    reused = [event for event in task_events if event.get("status") == "reused"]
    assert len(reused) == 1
    assert reused[0]["original_check_ref"]["task"] == "one"
    assert reused[0]["ignored_scope_sha256"]


def test_toolchain_pin_mismatch_disables_reuse(tmp_path):
    server, thread, url = _model_server()
    counter = tmp_path / "check-count.txt"
    check = [sys.executable, "-c",
             "from pathlib import Path; import sys; p=Path(sys.argv[1]); "
             "p.write_text((p.read_text() if p.exists() else '') + 'x')", str(counter)]
    plan = _plan(tmp_path / "plan.json", check=check, toolchain_pin="sha256:" + "0" * 64)
    try:
        result, run_dir = _run_plan(tmp_path, url, plan)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)

    assert result.returncode == 0, result.stderr
    assert counter.read_text(encoding="utf-8") == "xxxxx"
    assert not [event for event in _run_events(run_dir, "two") if event.get("status") == "reused"]


def test_failed_identical_integration_checks_are_each_executed(tmp_path):
    server, thread, url = _model_server()
    counter = tmp_path / "check-count.txt"
    script = ("from pathlib import Path; import sys; p=Path(sys.argv[1]); "
              "p.write_text((p.read_text() if p.exists() else '') + 'x'); "
              "raise SystemExit(Path.cwd().name == 'integration')")
    check = [sys.executable, "-c", script, str(counter)]
    plan_path = _plan(tmp_path / "plan.json", check=check,
                      toolchain_pin=_toolchain_fingerprint())
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan["tasks"][0]["checks"] = [check, check]
    plan["tasks"][0]["deduplicable_checks"] = [0, 1]
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    try:
        result, run_dir = _run_plan(tmp_path, url, plan_path)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)

    assert result.returncode == 1
    assert counter.read_text(encoding="utf-8") == "xxxxxx"
    integration = [event for event in _run_events(run_dir, "one")
                   if event.get("phase") == "integration" and event.get("status") != "incomplete"]
    assert [event["code"] for event in integration] == [1, 1]
    assert [event["status"] for event in integration] == ["completed", "completed"]


def test_ignored_file_mutation_during_reusable_check_fails_acceptance(tmp_path):
    server, thread, url = _model_server()
    check = [sys.executable, "-c",
             "from pathlib import Path; p=Path('work/__pycache__/new.pyc'); "
             "p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b'changed')"]
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({
        "version": 1, "name": "ignored mutation", "spec": "Ignored scoped files invalidate reuse.",
        "check_oracle_version": "test-oracle-v1",
        "check_toolchain_fingerprint": "sha256:" + "0" * 64,
        "tasks": [{"id": "one", "title": "one", "prompt": "Write marker.",
                   "paths": ["work/"], "checks": [check], "deduplicable_checks": [0]}],
        "integration_checks": [[sys.executable, "-c", "pass"]],
    }), encoding="utf-8")
    # The fixture worker must write a file under the declared directory.
    original_do_post = server.RequestHandlerClass.do_POST

    def write_under_work(handler):
        request = json.loads(handler.rfile.read(int(handler.headers["Content-Length"])))
        messages = request["messages"]
        if messages[-1]["role"] == "user":
            response = {"role": "assistant", "content": None, "tool_calls": [{
                "id": "write-work", "type": "function", "function": {"name": "write_file",
                "arguments": json.dumps({"path": "work/one.txt", "content": "ok\n"})}}]}
            reason = "tool_calls"
        else:
            response, reason = {"role": "assistant", "content": "Done"}, "stop"
        handler._send({"choices": [{"message": response, "finish_reason": reason}]})

    server.RequestHandlerClass.do_POST = write_under_work
    try:
        result, run_dir = _run_plan(tmp_path, url, plan)
    finally:
        server.RequestHandlerClass.do_POST = original_do_post
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)

    assert result.returncode == 1
    changed = [event for event in _run_events(run_dir, "one") if event.get("status") == "changed"]
    assert changed
    state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
    assert "ignored files under declared task paths" in state["tasks"]["one"]["error"]


def test_unmarked_side_effectful_checks_are_never_reused(tmp_path):
    server, thread, url = _model_server()
    counter = tmp_path / "check-count.txt"
    check = [sys.executable, "-c",
             "from pathlib import Path; import sys; p=Path(sys.argv[1]); "
             "p.write_text((p.read_text() if p.exists() else '') + 'x')", str(counter)]
    plan = _plan(tmp_path / "plan.json", check=check, deduplicate=False)
    try:
        result, run_dir = _run_plan(tmp_path, url, plan)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)

    assert result.returncode == 0, result.stderr
    assert counter.read_text(encoding="utf-8") == "xxxxx"
    integration = [event for task_id in ("one", "two") for event in _run_events(run_dir, task_id)
                   if event.get("phase") == "integration" and event.get("status") != "incomplete"]
    assert [event["status"] for event in integration] == ["completed"] * 3


def test_prior_task_regression_is_rechecked_after_later_merge(tmp_path):
    server, thread, url = _model_server()
    check = [sys.executable, "-c",
             "from pathlib import Path; raise SystemExit(Path('two.txt').exists())"]
    plan = _plan(tmp_path / "plan.json", check=check, deduplicate=False,
                 second_check=[sys.executable, "-c", "pass"])
    try:
        result, run_dir = _run_plan(tmp_path, url, plan)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)

    assert result.returncode == 1
    checks = [event for event in _run_events(run_dir, "one")
              if event.get("phase") == "integration" and event.get("status") != "incomplete"]
    assert [event["code"] for event in checks] == [0, 1]
