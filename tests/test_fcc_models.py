import io
import json
from http.client import HTTPConnection
from threading import Event

import pytest

from vanguard.cli import main

TOKEN = "fixture_fcc-token"


class FakeSocket:
    def __init__(self, response, stall=False):
        self.response = response
        self.stall = stall
        self.interrupted = Event()
        self.requests = []

    def sendall(self, request):
        self.requests.append(request)

    def makefile(self, mode):
        if not self.stall:
            return io.BytesIO(self.response)

        class StalledBody(io.BytesIO):
            def read(stream, size=-1):
                if not self.interrupted.wait(1):
                    raise OSError("read was not interrupted")
                return b""

        return StalledBody(self.response)

    def shutdown(self, how):
        self.interrupted.set()

    def close(self):
        pass


@pytest.fixture
def invoke(tmp_path, monkeypatch, capsys):
    config = tmp_path / "harness.toml"
    config.write_text('[profiles.claude]\nbackend = "claude"\ntransport = "fcc"\n', encoding="utf-8")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fixture-direct-key")

    def run(body, *, token=None, status=200, error=None, stall=False):
        if token is None:
            monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
        else:
            monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", token)
        response = (
            f"HTTP/1.1 {status} Fixture\r\nContent-Length: {len(body)}\r\n"
            f"Location: http://127.0.0.1:8083/{TOKEN}\r\n\r\n"
        ).encode() + body
        sock = FakeSocket(response, stall)
        connections = []

        def connect(connection):
            connections.append((connection.host, connection.port, connection.timeout))
            if error:
                raise error
            connection.sock = sock

        monkeypatch.setattr(HTTPConnection, "connect", connect)
        code = main(["--config", str(config), "models", "--profile", "claude"])
        return code, capsys.readouterr(), connections, sock.requests

    return run


@pytest.mark.parametrize("token", [TOKEN, None])
def test_cli_lists_original_model_ids_from_messages_view(invoke, token):
    models = [
        {"id": "anthropic/claude-sonnet-4-6", "display_name": "Claude Sonnet"},
        {"id": "openai/gpt-5.2", "display_name": "GPT 5.2"},
        {"id": "bedrock/us.anthropic.claude-v2:0", "display_name": "Claude on Bedrock"},
    ]
    body = json.dumps({"data": [{**model, "extra": TOKEN} for model in models]}).encode()
    code, output, connections, requests = invoke(body, token=token)
    assert code == 0, output.err
    assert output.err == ""
    assert json.loads(output.out) == models
    assert TOKEN not in output.out + output.err
    assert len(connections) == 1
    assert connections[0][:2] == ("127.0.0.1", 8082)
    assert len(requests) == 1
    request = requests[0]
    assert request.startswith(b"GET /v1/models?view=messages HTTP/1.1\r\n")
    if token:
        assert [line for line in request.split(b"\r\n") if line.startswith(b"Authorization:")] == [
            f"Authorization: Bearer {TOKEN}".encode()
        ]
    else:
        assert b"Authorization:" not in request


@pytest.mark.parametrize(
    ("body", "status", "error", "message"),
    [
        (b"{}", 302, None, "HTTP error"),
        (b"{}", 503, None, "HTTP error"),
        (b"", 200, OSError(TOKEN), "transport error"),
        (b"", 200, TimeoutError(TOKEN), "timed out"),
        (TOKEN.encode(), 200, None, "invalid payload"),
        (b'{"data":{}}', 200, None, "invalid payload"),
        (b'{"data":[null]}', 200, None, "invalid payload"),
        (b" " * 262145, 200, None, "byte limit"),
        (json.dumps({"data": [{"id": "test", "display_name": "Test"}] * 1001}).encode(),
         200, None, "record limit"),
    ],
)
def test_cli_rejects_bad_catalogs_with_safe_errors(invoke, body, status, error, message):
    code, output, connections, requests = invoke(body, token=TOKEN, status=status, error=error)
    assert code == 1
    assert message in output.err
    assert TOKEN not in output.err + output.out
    assert output.out == ""
    assert len(connections) == 1
    assert len(requests) == (0 if error else 1)


@pytest.mark.parametrize("line_break", ["\r", "\n", "\r\n"])
def test_cli_rejects_header_breaking_tokens_before_transport(invoke, line_break):
    code, output, connections, requests = invoke(b'{"data":[]}', token=f"{TOKEN}{line_break}extra")
    assert code == 1
    assert "requires a valid Bearer token" in output.err
    assert TOKEN not in output.out + output.err
    assert not connections
    assert not requests


def test_cli_omits_unsafe_catalog_entries(invoke):
    safe = {"id": "google/gemini", "display_name": "Gemini"}
    body = json.dumps({"data": [
        safe,
        {"id": "bad\x1bid", "display_name": "escape"},
        {"id": "provider/model", "display_name": "bidi\u202e"},
        {"id": f"provider/{TOKEN}", "display_name": "echo"},
        {"id": "provider/echo", "display_name": f"echo {TOKEN}"},
        {"id": "x" * 257, "display_name": "long"},
        {"id": "provider/long", "display_name": "x" * 257},
    ]}).encode()
    code, output, _, _ = invoke(body, token=TOKEN)
    assert code == 0
    assert output.err == ""
    assert json.loads(output.out) == [safe]


def test_cli_interrupts_stalled_catalog_body(invoke, monkeypatch):
    from vanguard import fcc_models

    monkeypatch.setattr(fcc_models, "_TIMEOUT", 0.1)
    code, output, _, requests = invoke(b'{"data":[]}', stall=True)
    assert code == 1
    assert "timed out" in output.err
    assert output.out == ""
    assert len(requests) == 1
