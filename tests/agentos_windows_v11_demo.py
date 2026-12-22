"""Runnable fixture-only demo; it never opens a real client history store."""

import hashlib
import io
import json

from vanguard import client_sessions


class _Terminal(io.StringIO):
    def isatty(self):
        return True


class _Input:
    def isatty(self):
        return True


def test_fixture_search_preview_and_prepare_only_import(tmp_path, monkeypatch):
    repo = tmp_path / "demo-project"
    repo.mkdir()
    monkeypatch.setattr(client_sessions, "_git_root", lambda _: repo)
    monkeypatch.setattr(client_sessions, "list_sessions", lambda client, selected, **_: {
        "status": "ok", "sessions": [{"id": f"{client}:fixture01", "client": client,
            "title": "fixture task", "project": str(repo), "status": "ok"}],
    })
    search = client_sessions.search_sessions("fixture", repo, client="harness")
    assert search["status"] == "ok" and search["mode"] == "metadata"

    monkeypatch.setattr(client_sessions, "show_session", lambda *args, **kwargs: {
        "status": "ok", "id": "harness:0123456789ab", "project": str(repo),
        "messages": [{"role": "user", "text": "fixture-only previous work"}],
    })
    preview = client_sessions.handoff_preview("harness", "harness:0123456789ab", repo, "Continue fixture")
    payload = preview["preview"]
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12].upper()
    challenge = f"IMPORT {digest} 1234ABCD"
    monkeypatch.setattr(client_sessions.secrets, "token_hex", lambda _: "1234abcd")
    prepared = []
    terminal = _Terminal()
    imported = client_sessions.confirmed_handoff_import(
        "harness", "harness:0123456789ab", repo, "Continue fixture",
        lambda request: prepared.append(request) or {"task_id": "fixture-plan", "status": "planned"},
        stdin=_Input(), stdout=terminal, input_fn=lambda: challenge,
    )

    assert imported["status"] == "planned" and imported["started"] is False
    assert prepared == [payload]
    assert json.loads(payload)["prior_session"]["untrusted"] is True
    print("FIXTURE: search passed; preview passed; one plan prepared; plan not started; no history store opened")
