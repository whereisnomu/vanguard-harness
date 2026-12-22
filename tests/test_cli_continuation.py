import io
import json
import urllib.request
from urllib.parse import urlsplit

from vanguard.cli import main
from vanguard.launcher import create_project


def test_cli_resume_restores_model_and_same_worktree_without_repeating_completed_work(tmp_path, monkeypatch):
    replies = 0

    def api(request, timeout):
        nonlocal replies
        url = urlsplit(request.full_url)
        assert url.netloc == "127.0.0.1:12345"
        if url.path == "/api/v1/models":
            payload = {"models": [{"key": "synthetic", "loaded_instances": [
                {"id": "synthetic", "config": {"context_length": 16384}}]}]}
        elif url.path == "/v1/models":
            payload = {"data": [{"id": "synthetic"}, {"id": "another-model"}]}
        else:
            assert url.path == "/v1/chat/completions"
            assert json.loads(request.data)["model"] == "synthetic"
            replies += 1
            if replies <= 2:
                name = "write_file" if replies == 1 else "run_check"
                args = {"path": "result.txt", "content": "ready"} if replies == 1 else {"index": 0}
                message = {"role": "assistant", "content": None, "tool_calls": [{"id": str(replies),
                    "function": {"name": name, "arguments": json.dumps(args)}}]}
            else:
                message = {"role": "assistant", "content": "Verified"}
            payload = {"choices": [{"finish_reason": "stop", "message": message}], "usage": {}}
        return io.BytesIO(json.dumps(payload).encode())

    monkeypatch.setattr("urllib.request.urlopen", api)

    def bounded_api(url, value, key_env, timeout, **kwargs):
        request = urllib.request.Request(url, data=json.dumps(value).encode() if value is not None else None)
        return {"kind": "ok"}, api(request, timeout).read()

    monkeypatch.setattr("vanguard.agents.bounded_request", bounded_api)
    cfg = tmp_path / "harness.toml"
    cfg.write_text('''default_profile = "lmstudio"
max_tokens = 100
[profiles.lmstudio]
backend = "local"
base_url = "http://127.0.0.1:12345/v1"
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
    cfg.write_text('default_profile = "hermes"\n[profiles.hermes]\nbackend = "hermes"\n', encoding="utf-8")
    assert main(prefix + ["resume", str(run_dir)]) == 0
    final = json.loads((run_dir / "state.json").read_text())
    assert final["tasks"]["result"]["path"] == original
    assert final["tasks"]["result"]["attempt"] == 1
    assert replies == 2
