import json

import honcho
import pytest

from vanguard.cli import honcho_sync


def cfg():
    return {"memory": {"honcho_key_env": "VANGUARD_TEST_KEY", "honcho_base_url": "https://example.invalid",
                       "honcho_workspace": "vanguard"}}


def test_explicit_exports_are_project_isolated_and_only_content_is_sent(tmp_path, monkeypatch):
    calls, messages = [], []
    class Peer:
        def message(self, content):
            return {"content": content}
    class Session:
        def add_messages(self, values):
            messages.extend(values)
    class Client:
        def __init__(self, **kwargs):
            calls.append(kwargs)
        def peer(self, name):
            return Peer()
        def session(self, name):
            return Session()
    monkeypatch.setenv("VANGUARD_TEST_KEY", "synthetic")
    monkeypatch.setattr(honcho, "Honcho", Client)
    for project in ("project-a", "project-b"):
        path = tmp_path / (project + ".json")
        path.write_text(json.dumps([{"project": project, "content": "Verified behavior", "evidence": "local-only"}]))
        assert honcho_sync(cfg(), path, "same-session-name")["sent"] == 1
    assert calls[0]["workspace_id"] != calls[1]["workspace_id"]
    assert messages == [{"content": "Verified behavior"}, {"content": "Verified behavior"}]


def test_mixed_project_export_is_rejected_before_network(tmp_path, monkeypatch):
    monkeypatch.setenv("VANGUARD_TEST_KEY", "synthetic")
    path = tmp_path / "mixed.json"
    path.write_text(json.dumps([{"project": "one", "content": "a"}, {"project": "two", "content": "b"}]))
    with pytest.raises(ValueError, match="exactly one project"):
        honcho_sync(cfg(), path, "shared")
