import json

import pytest

from vanguard import cli, client_sessions, mcp_server


CLIENTS = ("harness", "codex", "opencode", "pi")


def _session(client, repo, *, title="Needle in title", session_id="one", **extra):
    return {"client": client, "id": f"{client}:{session_id}", "title": title,
            "project": str(repo), "status": "ok", "updated_at": "2026-01-02T03:04:05Z",
            "source": f"{client} history", **extra}


def test_metadata_search_spans_projects_without_reading_content(tmp_path, monkeypatch):
    repo = tmp_path / "Current Project"
    other = tmp_path / "Other Project"
    calls = []

    def list_sessions(client, selected_repo, *, all_projects, limit, **_):
        calls.append((client, selected_repo, all_projects, limit))
        project = other if client == "pi" else repo
        return {"status": "ok", "sessions": [_session(client, project)]}

    monkeypatch.setattr(client_sessions, "_git_root", lambda _: repo)
    monkeypatch.setattr(client_sessions, "list_sessions", list_sessions)
    monkeypatch.setattr(client_sessions, "show_session",
                        lambda *args, **kwargs: pytest.fail("metadata search read session content"))

    result = client_sessions.search_sessions("needle", repo, client="all", all_projects=True)

    assert result["status"] == "ok"
    assert result["mode"] == "metadata"
    assert result["scope"] == "all-projects-metadata"
    assert [row["client"] for row in result["matches"]] == list(CLIENTS)
    assert all("snippet" not in row and "messages" not in row for row in result["matches"])
    assert result["persisted"] is False
    assert [call[0] for call in calls] == list(CLIENTS)
    assert all(call[2] is True and call[3] == client_sessions.MAX_SEARCH_PER_SOURCE for call in calls)


def test_content_search_reads_only_current_project_and_redacts_snippets(tmp_path, monkeypatch):
    repo = tmp_path / "Current Project"
    other = tmp_path / "Other Project"
    reads = []

    def list_sessions(client, selected_repo, *, all_projects, limit, **_):
        assert all_projects is False
        return {"status": "ok", "sessions": [
            _session(client, repo, session_id="current"),
            _session(client, other, session_id="foreign"),
        ]}

    def show_session(client, session_id, selected_repo, **_):
        reads.append(session_id)
        return {"status": "ok", "messages": [{"role": "user", "text":
                "\x1b[31mneedle\x1b[0m context password=hunter2\x1b[0m"}]}

    monkeypatch.setattr(client_sessions, "_git_root", lambda _: repo)
    monkeypatch.setattr(client_sessions, "list_sessions", list_sessions)
    monkeypatch.setattr(client_sessions, "show_session", show_session)

    result = client_sessions.search_sessions("needle", repo, client="codex", content=True)

    assert result["status"] == "partial"  # Foreign metadata is reported, not opened.
    assert result["mode"] == "content"
    assert result["scope"] == "current-project-content"
    assert reads == ["codex:current"]
    assert len(result["matches"]) == 1
    snippet = result["matches"][0]["snippet"]
    assert "needle" in snippet
    assert "hunter2" not in snippet
    assert "\x1b" not in snippet
    assert "[REDACTED]" in snippet
    assert "untrusted" in result["matches"][0]["trust"]


def test_content_search_rejects_all_projects_and_limits_work(tmp_path, monkeypatch):
    repo = tmp_path / "Current Project"
    monkeypatch.setattr(client_sessions, "_git_root", lambda _: repo)
    with pytest.raises(ValueError, match="current project"):
        client_sessions.search_sessions("needle", repo, content=True, all_projects=True)

    def full_source(client, selected_repo, *, limit, **_):
        return {"status": "ok", "sessions": [_session(client, repo, session_id=f"id_{n}")
                                               for n in range(limit)]}

    monkeypatch.setattr(client_sessions, "list_sessions", full_source)
    result = client_sessions.search_sessions("absent", repo, client="harness", limit=50)
    assert result["scanned"] == client_sessions.MAX_SEARCH_PER_SOURCE
    assert result["status"] == "partial"
    assert "source-budget-reached" in result["sources"]["harness"]["incomplete_reasons"]


def test_search_reports_adapter_failures_and_keeps_other_results(tmp_path, monkeypatch):
    repo = tmp_path / "Current Project"

    def list_sessions(client, selected_repo, **_):
        if client == "opencode":
            return {"status": "not-installed", "sessions": []}
        return {"status": "ok", "sessions": [_session(client, repo)]}

    monkeypatch.setattr(client_sessions, "_git_root", lambda _: repo)
    monkeypatch.setattr(client_sessions, "list_sessions", list_sessions)
    result = client_sessions.search_sessions("needle", repo, client="all")
    assert result["status"] == "partial"
    assert len(result["matches"]) == 3
    assert result["sources"]["opencode"]["incomplete_reasons"] == ["source-not-installed"]


def test_search_redacts_sensitive_title_and_query_metadata(tmp_path, monkeypatch):
    repo = tmp_path / "Current Project"
    monkeypatch.setattr(client_sessions, "_git_root", lambda _: repo)
    monkeypatch.setattr(client_sessions, "list_sessions", lambda client, selected_repo, **_: {
        "status": "ok", "sessions": [_session(client, repo, title="needle Bearer abc123")],
    })

    result = client_sessions.search_sessions("needle", repo, client="harness")

    assert result["matches"][0]["title"] == "needle Bearer [REDACTED]"
    assert "abc123" not in json.dumps(result)


def test_cli_requires_explicit_repo_for_content_search(monkeypatch, capsys):
    monkeypatch.setattr(client_sessions, "search_sessions",
                        lambda *args, **kwargs: pytest.fail("search must be blocked before content access"))
    assert cli.main(["sessions", "search", "--query", "needle", "--content"]) == 1
    assert "Pass --repo explicitly" in capsys.readouterr().err


def test_mcp_service_uses_the_same_search_contract(tmp_path, monkeypatch):
    repo = tmp_path / "Current Project"
    root = tmp_path / "vanguard"
    root.mkdir()
    (root / "harness.toml").write_text("default_profile = 'hermes'\n", encoding="utf-8")
    monkeypatch.setattr(mcp_server, "_git_root", lambda _: repo)
    monkeypatch.setattr(client_sessions, "_git_root", lambda _: repo)
    monkeypatch.setattr(client_sessions, "list_sessions",
                        lambda client, selected_repo, **_: {"status": "ok",
                            "sessions": [_session(client, repo)]})

    service = mcp_server.VanguardMCPService(root=root)
    via_mcp = service.sessions_search(str(repo), "needle", client="harness", limit=3)
    via_library = client_sessions.search_sessions("needle", repo, client="harness", limit=3,
                                                  harness_root=root)
    assert via_mcp == via_library
    assert json.dumps(via_mcp)
