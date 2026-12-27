import hashlib
import io
import json

import pytest

from vanguard import cli, client_sessions, mcp_server


class _Terminal(io.StringIO):
    def isatty(self):
        return True


class _InputTerminal:
    def __init__(self, interactive=True):
        self.interactive = interactive

    def isatty(self):
        return self.interactive


def _session(monkeypatch, *, text="Continue from this point", project="C:/project"):
    monkeypatch.setattr(client_sessions, "show_session", lambda *args, **kwargs: {
        "client": "harness", "status": "ok", "id": "harness:0123456789ab",
        "title": "Selected session", "project": project,
        "messages": [{"role": "user", "text": text}],
    })


def _challenge(payload, nonce="A1B2C3D4"):
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12].upper()
    return f"IMPORT {digest} {nonce}"


def test_typed_import_passes_exact_preview_once_and_never_starts_plan(tmp_path, monkeypatch):
    _session(monkeypatch)
    monkeypatch.setattr(client_sessions.secrets, "token_hex", lambda _: "a1b2c3d4")
    payload = client_sessions.handoff_preview("harness", "harness:0123456789ab", tmp_path,
                                               "Continue the reviewed fix")['preview']
    calls = []
    stdout = _Terminal()

    result = client_sessions.confirmed_handoff_import(
        "harness", "harness:0123456789ab", tmp_path, "Continue the reviewed fix",
        lambda request: calls.append(request) or {"task_id": "new-plan", "status": "planned"},
        stdin=_InputTerminal(), stdout=stdout, input_fn=lambda: _challenge(payload),
    )

    assert result["status"] == "planned"
    assert result["started"] is False
    assert result["source_changed"] is False
    assert calls == [payload]
    assert payload in stdout.getvalue()
    imported = json.loads(calls[0])
    assert imported["target_task"] == "Continue the reviewed fix"
    assert imported["prior_session"] == {
        "client": "harness", "id": "harness:0123456789ab", "project": "C:/project",
        "untrusted": True, "redaction": "best-effort",
        "messages": [{"role": "user", "text": "Continue from this point"}],
    }
    assert "untrusted historical evidence" in imported["instruction"]
    assert _challenge(payload) in stdout.getvalue()


@pytest.mark.parametrize("response", ["", "IMPORT WRONG", None])
def test_mismatch_and_eof_create_no_plan(tmp_path, monkeypatch, response):
    _session(monkeypatch)
    monkeypatch.setattr(client_sessions.secrets, "token_hex", lambda _: "deadbeef")
    writes = []

    def answer():
        if response is None:
            raise EOFError
        return response

    result = client_sessions.confirmed_handoff_import(
        "harness", "harness:0123456789ab", tmp_path, "Continue",
        lambda request: writes.append(request), stdin=_InputTerminal(), stdout=_Terminal(), input_fn=answer,
    )
    assert result["status"] == "cancelled"
    assert result["written"] is False
    assert writes == []


def test_noninteractive_import_stops_before_reading_session_or_writing(tmp_path, monkeypatch):
    monkeypatch.setattr(client_sessions, "handoff_preview",
                        lambda *args, **kwargs: pytest.fail("noninteractive import read session content"))
    writes = []
    result = client_sessions.confirmed_handoff_import(
        "harness", "harness:0123456789ab", tmp_path, "Continue",
        lambda request: writes.append(request), stdin=_InputTerminal(False), stdout=_Terminal(),
    )
    assert result["status"] == "interactive-required"
    assert writes == []


def test_preview_neutralizes_terminal_sequences_and_redacts_secrets(tmp_path, monkeypatch):
    _session(monkeypatch, text="\x1b[31mneedle\x1b[0m ghp_123456789012345678901234567890123456")
    result = client_sessions.handoff_preview("harness", "harness:0123456789ab", tmp_path,
                                             "Use password=do-not-leak")
    assert result["status"] == "ok"
    assert "\x1b" not in result["preview"]
    assert "ghp_123456789012345678901234567890123456" not in result["preview"]
    assert "do-not-leak" not in result["preview"]
    parsed = json.loads(result["preview"])
    assert parsed["prior_session"]["untrusted"] is True
    assert "[REDACTED]" in result["preview"]


def test_cli_import_calls_prepare_task_once_without_run_route(tmp_path, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(cli, "config", lambda _: ({}, tmp_path / "harness"))

    def prepare(service, repo_path, request, profile, client_identity, job, decision):
        calls.append((repo_path, request, profile))
        assert decision["goal_id"]
        return {"task_id": "planned-once", "status": "planned"}

    monkeypatch.setattr(mcp_server.VanguardMCPService, "prepare_ready", prepare)
    monkeypatch.setattr(client_sessions, "confirmed_handoff_import", lambda *args, **kwargs: {
        "status": "planned", "plan": args[4]("exact preview payload"), "started": False,
    })

    code = cli.main(["sessions", "import", "--client", "harness", "--id", "harness:0123456789ab",
                     "--repo", str(tmp_path), "--task", "Continue", "--profile", "lmstudio"])

    assert code == 0
    assert calls == [(str(tmp_path.resolve()), "exact preview payload", "lmstudio")]
    assert json.loads(capsys.readouterr().out)["started"] is False
