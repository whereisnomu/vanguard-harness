import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from vanguard.agents import ChatClient, LocalWorker, ProviderUnavailable
from vanguard.cli import worker_for
from vanguard.budget import RunBudget, validate_budget
from vanguard.sessions import WorkPaused


def test_worker_uses_explicit_fallback_only_for_provider_unavailability(tmp_path):
    class Primary:
        model = "primary"

        def complete(self, *args):
            raise ProviderUnavailable("Model API returned HTTP 503")

    class Backup:
        model = "backup"

        def complete(self, *args):
            return {"role": "assistant", "content": "Done"}, {"total_tokens": 5}

    worker = LocalWorker(Primary(), fallback_client=Backup())
    result = worker({"id": "task", "paths": ["file"], "checks": []}, tmp_path,
                    {"spec": "Work", "run_dir": str(tmp_path), "timeout": 3})
    assert result["model"] == "backup"
    assert result["fallback_used"] is True


def test_remote_fallback_is_rejected_before_dispatch(tmp_path):
    selected = {"backend": "local", "model": "primary", "fallback": {
        "base_url": "https://example.com/v1", "model": "backup"}}
    with pytest.raises(ValueError, match="loopback"):
        worker_for(selected, {}, tmp_path)


def test_role_budgets_are_independent_and_survive_resume(tmp_path):
    settings = {"role_max_steps": {"researcher": 1, "implementer": 2}}
    budget = RunBudget(tmp_path, settings)
    budget.take("worker", "researcher")
    with pytest.raises(WorkPaused, match="researcher"):
        budget.take("model", "researcher")
    budget.take("worker", "implementer")
    resumed = RunBudget(tmp_path, settings, resume=True)
    resumed.take("model", "implementer")
    with pytest.raises(WorkPaused, match="implementer"):
        resumed.take("tool", "implementer")
    with pytest.raises(ValueError):
        validate_budget({"role_max_steps": {"unknown": 1}})


def test_seed_and_reported_model_metadata_are_recorded(monkeypatch):
    client = ChatClient(model="model-a", seed=42)
    seen = {}

    def request(path, payload):
        seen.update(payload)
        return {"model": "model-a-2026", "system_fingerprint": "fp_123", "usage": {"total_tokens": 9},
                "choices": [{"message": {"role": "assistant", "content": "ok"}}]}

    monkeypatch.setattr(client, "request", request)
    _, usage = client.complete([{"role": "user", "content": "hello"}])
    assert seen["seed"] == 42
    assert usage["model_metadata"] == {"model": "model-a-2026", "system_fingerprint": "fp_123", "requested_seed": 42}
    with pytest.raises(ValueError, match="seed"):
        ChatClient(seed=True)


def test_http_503_switches_only_to_explicit_local_endpoint(tmp_path):
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"models": []}')

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append(payload["model"])
            if payload["model"] == "primary":
                self.send_response(503)
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"choices": [{"message": {"role": "assistant", "content": "Done"}}],
                                         "usage": {"total_tokens": 3}}).encode())

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/v1"
        worker = worker_for({"backend": "local", "base_url": url, "model": "primary",
                             "fallback": {"base_url": url, "model": "backup"}}, {}, tmp_path)
        result = worker({"id": "task", "paths": ["file"], "checks": []}, tmp_path,
                        {"spec": "Work", "run_dir": str(tmp_path), "timeout": 3})
        assert calls == ["primary", "backup"]
        assert result["fallback_used"] and result["model"] == "backup"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
