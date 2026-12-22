import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import pytest

from vanguard.cli import planner_for, worker_for
from vanguard.client_identity import opencode_model
from vanguard.mcp_server import VanguardMCPService, _check_opencode_route
from vanguard.opencode_adapter import OpenCodeClient, OpenCodeWorker
from vanguard.profiles import resolve_profile, saved_selection


def test_compatible_profile_routes_without_codex():
    cfg = {"default_profile": "api", "profiles": {
        "api": {"backend": "openai-compatible", "base_url": "https://example.invalid/v1",
                "model": "fixture", "key_env": "VANGUARD_FIXTURE_KEY"},
        "codex": {"backend": "codex"},
    }}
    name, selected = resolve_profile(cfg)
    with patch("vanguard.cli.shutil.which", side_effect=AssertionError("Codex lookup")):
        assert name == "api"
        assert planner_for(selected, cfg, Path.cwd(), Path.cwd()).model == "fixture"
        assert worker_for(selected, cfg, Path.cwd()).client.model == "fixture"
    assert saved_selection({"selected": selected}) == selected


def test_opencode_uses_explicit_model_and_never_codex():
    selected = {"backend": "opencode", "model": "subq/fixture"}
    with patch("vanguard.cli.shutil.which", side_effect=AssertionError("Codex lookup")):
        client = planner_for(selected, {}, Path.cwd(), Path.cwd())
        worker = worker_for(selected, {}, Path.cwd())
    assert isinstance(client, OpenCodeClient)
    assert isinstance(worker, OpenCodeWorker)
    assert saved_selection({"selected": selected}) == selected
    with (patch("vanguard.opencode_adapter._executable", side_effect=lambda value: value),
          patch("vanguard.opencode_adapter.run", return_value={
              "code": 0, "output": json.dumps({"type": "text", "part": {"text": '{"ok":true}'}}),
              "seconds": 1,
          }) as run):
        assert client.complete([{"role": "user", "content": "plan"}])[0]["content"] == '{"ok":true}'
    argv = run.call_args.args[0]
    assert argv[0] == "opencode"
    assert argv[argv.index("--model") + 1] == "subq/fixture"
    assert "--auto" not in argv
    assert json.loads(run.call_args.kwargs["env"]["OPENCODE_CONFIG_CONTENT"])["small_model"] == "subq/fixture"


def test_opencode_requires_known_model_and_uses_project_default(tmp_path):
    (tmp_path / "opencode.json").write_text('{"model":"subq/fixture"}', encoding="utf-8")
    assert opencode_model(tmp_path, {}) == "subq/fixture"
    assert opencode_model(tmp_path, {"provider": "custom", "model": "other",
                                     "model_source": "declared"}) == "custom/other"
    with pytest.raises(ValueError, match="OpenCode model"):
        OpenCodeClient("opencode", tmp_path, None)


def test_opencode_errors_do_not_become_success():
    client = OpenCodeClient("opencode", Path.cwd(), "subq/fixture")
    with (patch("vanguard.opencode_adapter._executable", side_effect=lambda value: value),
          patch("vanguard.opencode_adapter.run", return_value={
              "code": 0, "output": '{"type":"error","error":{"name":"failure"}}', "seconds": 1,
          })):
        with pytest.raises(RuntimeError, match="OpenCode"):
            client.complete([{"role": "user", "content": "plan"}])


def test_mcp_opencode_routes_to_its_model_without_codex(tmp_path):
    (tmp_path / "opencode.json").write_text('{"model":"subq/fixture"}', encoding="utf-8")
    service = VanguardMCPService.__new__(VanguardMCPService)
    service.root = tmp_path
    service.cfg = {"default_profile": "codex", "profiles": {
        "codex": {"backend": "codex"}, "opencode": {"backend": "opencode"},
    }}
    with patch("vanguard.mcp_server.planner_for", side_effect=RuntimeError("captured")) as planner:
        with pytest.raises(RuntimeError, match="captured"):
            service.prepare_ready(tmp_path, "request", None, {"client": "opencode"}, None, {})
        assert planner.call_args.args[0] == {"backend": "opencode", "model": "subq/fixture"}
    with patch("vanguard.mcp_server.planner_for", side_effect=RuntimeError("captured")) as planner:
        with pytest.raises(RuntimeError, match="captured"):
            service.prepare_ready(tmp_path, "request", None, {"client": "opencode"}, None, {},
                                  client_model="subq/session")
        assert planner.call_args.args[0]["model"] == "subq/session"
    with pytest.raises(ValueError, match="cannot route to Codex"):
        service.prepare_ready(tmp_path, "request", "codex", {"client": "opencode"}, None, {})


@pytest.mark.parametrize("selected", [
    {"backend": "codex"},
    {"backend": "hermes", "provider": "openai-codex"},
    {"backend": "hermes"},
    {"backend": "opencode", "model": "provider/codex"},
    {"backend": "opencode", "model": "openai/gpt-fixture"},
])
def test_opencode_rejects_codex_routes(selected):
    with pytest.raises(ValueError, match="cannot route to Codex"):
        _check_opencode_route(selected)


def test_compatible_key_is_required_before_network(monkeypatch):
    monkeypatch.delenv("VANGUARD_FIXTURE_KEY", raising=False)
    selected = {"backend": "openai-compatible", "base_url": "https://example.invalid/v1",
                "model": "fixture", "key_env": "VANGUARD_FIXTURE_KEY"}
    client = planner_for(selected, {}, Path.cwd(), Path.cwd())
    with patch("urllib.request.urlopen", side_effect=AssertionError("network")):
        with pytest.raises(ValueError, match="VANGUARD_FIXTURE_KEY"):
            client.complete([{"role": "user", "content": "plan"}])


def test_compatible_request_options():
    selected = {"backend": "openai-compatible", "base_url": "https://example.invalid/v1",
                "model": "fixture", "max_tokens_field": "max_completion_tokens", "send_temperature": False}
    client = planner_for(selected, {}, Path.cwd(), Path.cwd())
    with patch.object(client, "request", return_value={"choices": [{"message": {"content": "ok"}}]}) as request:
        client.complete([{"role": "user", "content": "plan"}])
    payload = request.call_args.args[1]
    assert payload["max_completion_tokens"] == 3072
    assert "temperature" not in payload and "max_tokens" not in payload


def test_opencode_worker_passes_scope_and_pinned_model(tmp_path):
    worker = OpenCodeWorker("opencode", "subq/fixture")
    task = {"id": "test", "paths": ["src/"], "role": "implementer",
            "checks": [["{python}", "-m", "pytest", "-q"]]}
    context = {"spec": "Implement the change", "goal": {"objective": "change"}}
    with (patch("vanguard.opencode_adapter._executable", side_effect=lambda value: value),
          patch("vanguard.opencode_adapter.run", return_value={
              "code": 0, "output": '{"type":"text","part":{"text":"Done"}}', "seconds": 2,
          }) as run):
        assert worker(task, tmp_path, context)["backend"] == "opencode"
    assert run.call_args.args[0][-2:] == ["--model", "subq/fixture"]
    assert '"paths": ["src/"]' in run.call_args.kwargs["input_text"]


def test_authorized_api_does_not_follow_redirect(monkeypatch):
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            self.send_response(302 if self.path == "/v1/models" else 200)
            self.send_header("Location", "/redirect-target")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("VANGUARD_FIXTURE_KEY", "fixture-key")
    try:
        selected = {"backend": "openai-compatible", "base_url": f"http://127.0.0.1:{server.server_port}/v1",
                    "key_env": "VANGUARD_FIXTURE_KEY"}
        client = planner_for(selected, {}, Path.cwd(), Path.cwd())
        with pytest.raises(RuntimeError, match="HTTP 302"):
            client.models()
        assert seen == ["/v1/models"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
