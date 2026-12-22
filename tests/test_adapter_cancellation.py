import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from vanguard.agents import ChatClient, CodexWorker, HermesWorker, LocalWorker


def test_http_slow_drip_body_cannot_outlive_deadline():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "100")
            self.end_headers()
            try:
                for _ in range(250):
                    self.wfile.write(b" ")
                    self.wfile.flush()
                    time.sleep(0.04)
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client = ChatClient(f"http://127.0.0.1:{server.server_port}/v1", timeout=15)
    started = time.monotonic()
    try:
        with pytest.raises((TimeoutError, RuntimeError)):
            client.request("/models", deadline=started + 0.18)
        # Windows process-tree termination may take time on a busy CI runner.
        # The response takes ten seconds, so the deadline must still interrupt it.
        assert time.monotonic() - started < 3
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("worker", [HermesWorker("cli", "home"), CodexWorker("cli")])
def test_opaque_worker_passes_deadline_cancel_and_stdin(worker, monkeypatch, tmp_path):
    observed = {}

    def fake_run(argv, cwd, timeout, env=None, input_text=None, **kwargs):
        observed.update(timeout=timeout, input_text=input_text, **kwargs)
        return {"code": 0, "output": "ok", "seconds": 0.01, "stop_reason": None}

    monkeypatch.setattr("vanguard.agents.run", fake_run)
    monkeypatch.setattr("vanguard.agents.messages_for", lambda *args, **kwargs: [{"content": "bounded prompt"}])
    monkeypatch.setattr("vanguard.agents.hermes_config_preflight", lambda *args, **kwargs:
                        {"ready": True, "issues": []})
    context = {"run_dir": str(tmp_path), "timeout": 4, "deadline": time.monotonic() + 0.2,
               "cancel": threading.Event(), "cancellation_grace": 0.03}
    worker({"id": "task", "checks": []}, tmp_path, context)
    assert observed["timeout"] <= 0.2 + 1e-9
    assert observed["deadline"] == context["deadline"]
    assert observed["cancel_event"] is context["cancel"]
    assert observed["cancellation_grace"] == 0.03
    assert "bounded prompt" in observed["input_text"]


def test_legacy_client_signature_still_works_with_deadline(tmp_path):
    class LegacyClient:
        model = "synthetic"

        def complete(self, messages, tools=None):
            return {"role": "assistant", "content": "finished"}, {}

    result = LocalWorker(LegacyClient())(
        {"id": "legacy", "paths": [], "checks": []}, tmp_path,
        {"spec": "Finish", "run_dir": str(tmp_path), "timeout": 2,
         "deadline": time.monotonic() + 1, "cancel": threading.Event()})
    assert result["summary"] == "finished"
