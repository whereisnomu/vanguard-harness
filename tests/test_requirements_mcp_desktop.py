import json
from unittest.mock import Mock

import pytest

from vanguard.desktop import VanguardDesktop
from vanguard.launcher import create_project
from vanguard.mcp_server import VanguardMCPService

REQUEST = "Сравни JSON и TOML"


def test_mcp_pending_is_project_and_request_bound(tmp_path, monkeypatch):
    from vanguard import mcp_server
    repo = create_project(tmp_path / "project")
    other = create_project(tmp_path / "other")
    service = VanguardMCPService(root=tmp_path)
    planner = Mock()
    planner.complete.return_value = ({"content": json.dumps({
        "version": 1, "name": "fixture", "spec": "Compare files.",
        "tasks": [{"id": "read", "title": "Read", "prompt": "Read files",
                   "classification": {"intent": "inspect", "domain": "software",
                                      "rationale": "Read files", "confidence": 1,
                                      "tools": [], "unavailable": []},
                   "paths": ["report.md"], "checks": [["{python}", "-V"]]}],
        "integration_checks": [["{python}", "-V"]]
    })}, {})
    factory = Mock(return_value=planner)
    monkeypatch.setattr(mcp_server, "planner_for", factory)
    first = service.prepare_task(repo, REQUEST, "lmstudio")
    assert first["status"] == "awaiting_requirements"
    key = first["intake_id"]
    for path, text in [(other, REQUEST), (repo, "Сравни XML и CSV")]:
        with pytest.raises(ValueError):
            service.prepare_task(path, text, "lmstudio", intake_id=key, answers={"metric": "время ответа"})
    partial = service.prepare_task(repo, REQUEST, "lmstudio", intake_id=key, answers={"metric": "время ответа"})
    assert [gap["id"] for gap in partial["gaps"]] == ["comparison_method"]
    assert service.list_tasks(repo)["tasks"][0]["intake_id"] == key
    assert service.task_status(key)["status"] == "awaiting_requirements"
    assert not factory.called
    service = VanguardMCPService(root=tmp_path)
    result = service.prepare_task(repo, REQUEST, "lmstudio", intake_id=key,
                                  answers={"comparison_method": "на одинаковых данных"})
    assert result["task_id"] == key
    assert "время ответа" in result["plan"]["spec"]
    assert "на одинаковых данных" in result["plan"]["spec"]
    with pytest.raises(ValueError):
        service.prepare_task(repo, REQUEST, "lmstudio", intake_id=key)
    assert planner.complete.call_count == 1


def test_research_asks_before_creating_a_workspace(tmp_path):
    service = VanguardMCPService(root=tmp_path)
    repo = create_project(tmp_path / "project")
    text = "Изучи методы кэширования"
    first = service.research_init(repo, "cache", text)
    assert not (repo / "research").exists()
    result = service.research_init(repo, "cache", text, intake_id=first["intake_id"], answers={
        "search_scope": "Документация Redis", "source_trust": "Официальные первоисточники"})
    workspace = repo / "research/cache"
    assert result["workspace"] == str(workspace)
    assert "Документация Redis" in (workspace / "charter.md").read_text(encoding="utf-8")


def test_desktop_skips_model_selection_when_user_postpones(tmp_path, monkeypatch):
    from tkinter import simpledialog
    ui = object.__new__(VanguardDesktop)
    ui.voice_recording = ui.busy = False
    ui.root, ui.ui_state, ui.ui_file = tmp_path, {}, tmp_path / "ui.json"
    ui.window = None
    ui.request, ui.backend, ui.status = Mock(), Mock(), Mock()
    ui.backend.get.return_value = "lmstudio"
    ui.request.get.return_value = REQUEST
    ui._repo = Mock(return_value=tmp_path)
    ui._save_state, ui._render_pending_request, ui._background = Mock(), Mock(), Mock()
    ask = Mock(side_effect=["время ответа", None, "на одинаковых данных"])
    monkeypatch.setattr(simpledialog, "askstring", ask)
    ui.prepare()
    assert not ui._background.called
    ui.prepare()
    assert ask.call_count == 3
    assert "comparison_method" in str(ask.call_args)
    assert ui._background.call_count == 1
