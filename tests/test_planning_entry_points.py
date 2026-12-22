import json

import pytest

from vanguard import cli
from vanguard.launcher import create_project


class RecordingPlanner:
    def __init__(self):
        self.requests = []

    def complete(self, messages):
        self.requests.append(json.loads(messages[1]["content"]))
        return {"content": json.dumps({
            "version": 1,
            "name": "Greeting",
            "spec": "Create greeting.txt.",
            "tasks": [{
                "id": "greeting",
                "title": "Greeting",
                "prompt": "Write hello",
                "paths": ["greeting.txt"],
                "checks": [["verify"]],
                "classification": {
                    "intent": "implement", "domain": "software", "rationale": "Create the file.",
                    "confidence": 1, "tools": [], "unavailable": [],
                },
            }],
            "integration_checks": [["verify"]],
        })}, {}


@pytest.fixture
def planning_project(tmp_path):
    root = tmp_path / "harness"
    skill = root / ".agents" / "skills" / "test-skill"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text(
        "---\nname: test-skill\ndescription: A test skill.\n---\n", encoding="utf-8",
    )
    config = root / "harness.toml"
    config.write_text('default_profile = "custom"\n[profiles.custom]\nbackend = "local"\n', encoding="utf-8")
    return root, config, create_project(tmp_path / "project")


def assert_classification_request(planner, skill_name="test-skill", description="A test skill."):
    assert len(planner.requests) == 1
    request = planner.requests[0]
    assert request["worker_backend"] == "local"
    catalog = request["capability_catalog"]
    assert catalog["skills"] == [{"name": skill_name, "description": description}]
    tool = next(tool for tool in catalog["tools"] if tool["name"] == "modern_web_guidance")
    assert tool["backends"] == ["local"]
    assert tool["required_skills"] == ["modern-web-guidance"]


def test_cli_plan_classifies_for_selected_worker(planning_project, monkeypatch):
    root, config, repo = planning_project
    request = root / "request.md"
    request.write_text("Create a greeting", encoding="utf-8")
    planner = RecordingPlanner()
    monkeypatch.setattr(cli, "planner_for", lambda *_: planner)

    assert cli.main(["--config", str(config), "plan", "--repo", str(repo),
                     "--request-file", str(request), "--out", str(root / "plan.json")]) == 0
    assert_classification_request(planner)


def test_launcher_classifies_for_selected_worker(planning_project, monkeypatch):
    from vanguard import launcher

    root, config, repo = planning_project
    planner = RecordingPlanner()
    monkeypatch.setattr(cli, "planner_for", lambda *_: planner)
    inputs = iter(["1", str(repo), "Create a greeting", ".", "custom", "n", "0"])
    monkeypatch.setattr("builtins.input", lambda *_: next(inputs))

    assert launcher.menu({"profiles": {"custom": {"backend": "local"}}}, root, config) == 0
    assert_classification_request(planner)
    assert len(list((root / ".vanguard" / "jobs").glob("*/plan.json"))) == 1
    assert not (root / ".vanguard" / "runs").exists()


def test_mcp_classifies_for_selected_worker(planning_project, monkeypatch):
    from vanguard import mcp_server

    root, config, repo = planning_project
    planner = RecordingPlanner()
    monkeypatch.setattr(mcp_server, "planner_for", lambda *_: planner)

    service_root = root.parent / "service"
    installed_skill = service_root / ".agents" / "skills" / "installed-skill"
    installed_skill.mkdir(parents=True)
    (installed_skill / "SKILL.md").write_text(
        "---\nname: installed-skill\ndescription: Installed MCP skill.\n---\n", encoding="utf-8",
    )
    service = mcp_server.VanguardMCPService(service_root, config)
    result = service.prepare_task(str(repo), "Create a greeting")

    assert result["status"] == "planned"
    assert result["profile"] == "custom"
    assert_classification_request(planner, "installed-skill", "Installed MCP skill.")


def test_desktop_classifies_for_selected_worker(planning_project, monkeypatch):
    from types import SimpleNamespace

    from vanguard.desktop import VanguardDesktop

    root, _, repo = planning_project
    planner = RecordingPlanner()
    monkeypatch.setattr(cli, "planner_for", lambda *_: planner)
    ui = VanguardDesktop.__new__(VanguardDesktop)
    ui.root = root
    ui.cfg = {"profiles": {"custom": {"backend": "local"}}}
    ui.voice_recording = ui.busy = False
    ui.request = SimpleNamespace(get=lambda *_: "Create a greeting", delete=lambda *_: None)
    ui.backend = SimpleNamespace(get=lambda: "custom")
    ui.status = SimpleNamespace(set=lambda _: None)
    ui._repo = lambda: repo
    from vanguard.requirements_formalizer import require_ready
    ui._clarify = lambda *_: (None, {}, require_ready("Create a greeting"))
    ui._save_state = lambda: None
    ui._show_plan = lambda plan: setattr(ui, "prepared", {**plan, "phase": "planned"})
    ui._render_pending_request = ui.emit = lambda _: None
    ui.refresh_chats = lambda **_: None
    ui._background = lambda action, on_done: on_done(action())

    ui.prepare()

    assert ui.prepared["backend"] == "custom"
    assert ui.prepared["phase"] == "planned"
    assert_classification_request(planner)


def test_mcp_reports_impossible_route_after_one_model_call(planning_project, monkeypatch):
    from vanguard import mcp_server
    from vanguard.contracts import ContractError

    root, config, repo = planning_project

    class ImpossibleRoutePlanner(RecordingPlanner):
        def complete(self, messages):
            response, usage = super().complete(messages)
            plan = json.loads(response["content"])
            plan["tasks"][0]["classification"]["unavailable"] = ["skill:example"]
            return {"content": json.dumps(plan)}, usage

    planner = ImpossibleRoutePlanner()
    monkeypatch.setattr(mcp_server, "planner_for", lambda *_: planner)

    with pytest.raises(ContractError, match=r"greeting.*skill:example"):
        mcp_server.VanguardMCPService(root, config).prepare_task(str(repo), "Create a greeting")

    assert len(planner.requests) == 1
    assert not list((root / ".vanguard" / "jobs").glob("*/plan.json"))
