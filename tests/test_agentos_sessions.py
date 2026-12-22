import asyncio
import json

import pytest

import vanguard.cli as cli
import vanguard.client_sessions as client_sessions
import vanguard.launcher as launcher
import vanguard.mcp_server as mcp_server
from vanguard.mcp_server import VanguardMCPService, create_server


def test_cli_sessions_routes_all_project_scope_and_exact_id(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "project"
    repo.mkdir()
    seen = []
    monkeypatch.setattr(cli, "config", lambda args: ({}, tmp_path / "vanguard"))
    monkeypatch.setattr(client_sessions, "_git_root", lambda _path: repo)
    monkeypatch.setattr(cli, "ROOT", tmp_path / "vanguard")
    monkeypatch.setattr(client_sessions, "list_sessions", lambda client, selected, **kwargs:
                        seen.append((client, selected, kwargs)) or {"status": "ok", "sessions": []})
    assert cli.main(["sessions", "list", "--client", "pi", "--repo", str(repo), "--all-projects"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "ok"
    assert seen[0][0] == "pi" and seen[0][2]["all_projects"] is True

    with pytest.raises(SystemExit):
        cli.parser().parse_args(["sessions", "show", "--id", "pi:test"])


def test_handoff_cli_requires_exact_client_id_and_task():
    with pytest.raises(SystemExit):
        cli.parser().parse_args(["sessions", "handoff", "--client", "harness", "--id", "harness:0123456789ab"])


def test_mcp_history_tools_are_read_only_and_output_capped(tmp_path):
    (tmp_path / "harness.toml").write_text("", encoding="utf-8")
    server = create_server(VanguardMCPService(root=tmp_path))
    tools = asyncio.run(server.list_tools())
    by_name = {tool.name: tool for tool in tools}
    for name in ("vanguard_sessions_list", "vanguard_sessions_show", "vanguard_sessions_search",
                 "vanguard_sessions_handoff"):
        assert name in by_name
        assert by_name[name].annotations.read_only_hint is True
        assert by_name[name].annotations.destructive_hint is False
        assert by_name[name].annotations.open_world_hint is False

    result = json.loads(asyncio.run(mcp_server._async_history_json_result(
        lambda: {"status": "ok", "messages": [{"text": "x" * 40000}]})))
    assert result["status"] == "truncated"
    assert "messages" not in result


def test_mcp_service_passes_selected_project_and_history_only(tmp_path, monkeypatch):
    repo = tmp_path / "project"
    repo.mkdir()
    root = tmp_path / "vanguard"
    root.mkdir()
    (root / "harness.toml").write_text("", encoding="utf-8")
    service = VanguardMCPService(root=root)
    monkeypatch.setattr(mcp_server, "_git_root", lambda _path: repo)
    monkeypatch.setattr(client_sessions, "show_session", lambda client, session_id, project, **kwargs:
                        {"client": client, "id": session_id, "project": str(project), "status": "ok"})
    result = service.sessions_show(str(repo), "codex", "codex:thr_exact")
    assert result["id"] == "codex:thr_exact"
    assert result["project"] == str(repo)


def test_launcher_exposes_reviewed_session_flow(tmp_path, monkeypatch):
    calls = []
    answers = iter(["9", str(tmp_path), "harness", "harness:0123456789ab", "fix the regression", "0"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))
    monkeypatch.setattr(cli, "main", lambda argv: calls.append(argv) or 0)
    assert launcher.menu({}, tmp_path) == 0
    commands = [call[call.index("sessions") + 1] for call in calls]
    assert commands == ["list", "show", "handoff"]
    assert "harness:0123456789ab" in calls[1]
    assert calls[2][-2:] == ["--task", "fix the regression"]
