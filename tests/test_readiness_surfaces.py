import hashlib
import json

from vanguard.cli import main
from vanguard.mcp_server import VanguardMCPService, create_server


def test_cli_capabilities_reports_selected_route_as_safe_json(tmp_path, capsys):
    config = tmp_path / "harness.toml"
    config.write_text('[profiles.hermes]\nbackend = "hermes"\n', encoding="utf-8")

    assert main(["--config", str(config), "capabilities", "--profile", "hermes", "--json"]) == 0

    report = json.loads(capsys.readouterr().out)
    assert report["capabilities"]["files"]["status"] == "available"
    assert report["authentication"]["status"] == "unknown"
    assert "token" not in json.dumps(report).lower()


def test_mcp_capabilities_matches_cli_report(tmp_path, capsys):
    config = tmp_path / "harness.toml"
    config.write_text('[profiles.hermes]\nbackend = "hermes"\n', encoding="utf-8")
    service = VanguardMCPService(root=tmp_path, config_file=config)

    assert main(["--config", str(config), "capabilities", "--profile", "hermes", "--json"]) == 0
    cli_report = json.loads(capsys.readouterr().out)
    mcp = create_server(service)
    tool = next(tool for tool in mcp._tool_manager.list_tools()
                if tool.name == "vanguard_capabilities")
    mcp_report = service.capabilities("hermes")
    assert tool.name == "vanguard_capabilities"
    assert mcp_report == cli_report


def test_cli_plan_audit_reports_snapshot_without_planning(tmp_path, capsys, monkeypatch):
    from vanguard import cli
    from vanguard.launcher import create_project

    repo = create_project(tmp_path / "repo")
    (repo / "dirty.txt").write_text("local edit", encoding="utf-8")
    monkeypatch.setattr(cli, "planner_for", lambda *args: (_ for _ in ()).throw(AssertionError("planner called")))
    assert main(["plan", "--mode", "audit", "--repo", str(repo)]) == 0

    report = json.loads(capsys.readouterr().out)
    assert report["execution_allowed"] is False
    assert report["head"]
    assert report["fingerprint"]


def test_mcp_prepare_audit_accepts_dirty_tree_without_constructing_planner(tmp_path, monkeypatch):
    from vanguard.launcher import create_project
    import vanguard.mcp_server as mcp_server

    root = tmp_path / "vanguard"
    root.mkdir()
    config = root / "harness.toml"
    config.write_text('[profiles.hermes]\nbackend = "hermes"\n', encoding="utf-8")
    repo = create_project(tmp_path / "repo")
    (repo / "dirty.txt").write_text("uncommitted", encoding="utf-8")
    monkeypatch.setattr(mcp_server, "planner_for", lambda *args: (_ for _ in ()).throw(
        AssertionError("planner called")))

    report = VanguardMCPService(root=root, config_file=config).prepare_task(
        repo, "", profile="hermes", mode="audit")

    assert report["execution_allowed"] is False
    assert report["fingerprint"]
    assert report["capabilities"]["capabilities"]["files"]["status"] == "available"


def test_audit_snapshot_cannot_be_executed_through_cli_or_mcp(tmp_path, capsys):
    from vanguard.launcher import create_project

    repo = create_project(tmp_path / "repo")
    config = tmp_path / "harness.toml"
    config.write_text('[profiles.hermes]\nbackend = "hermes"\n', encoding="utf-8")
    plan = {
        "version": 1,
        "name": "Read-only audit",
        "spec": "An audit snapshot must never execute.",
        "tasks": [{
            "id": "must-not-run",
            "title": "Must not run",
            "prompt": "This task must not be dispatched.",
            "paths": ["must-not-run.txt"],
            "checks": [["{python}", "-c", "raise SystemExit('dispatched')"]],
        }],
        "integration_checks": [["{python}", "-c", "raise SystemExit('dispatched')"]],
        "execution_allowed": False,
    }
    plan_path = tmp_path / "audit.json"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")

    assert main(["--config", str(config), "run", str(plan_path), "--repo", str(repo)]) == 1
    assert "read-only" in capsys.readouterr().err.lower()

    job = tmp_path / ".vanguard" / "jobs" / "a1b2c3d4e5f6"
    job.mkdir(parents=True)
    plan_bytes = json.dumps(plan).encode("utf-8")
    (job / "plan.json").write_bytes(plan_bytes)
    (job / "lifecycle.json").write_text(json.dumps({
        "plan_sha256": hashlib.sha256(plan_bytes).hexdigest(),
    }), encoding="utf-8")
    service = VanguardMCPService(root=tmp_path, config_file=config)

    try:
        service.run_task("a1b2c3d4e5f6")
    except ValueError as exc:
        assert "read-only" in str(exc).lower()
    else:
        raise AssertionError("MCP execution accepted a read-only audit snapshot")
