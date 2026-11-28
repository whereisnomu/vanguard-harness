"""Deterministic tests for project-local fast browser readiness."""

import importlib.util
import json
from pathlib import Path
from subprocess import CompletedProcess

import pytest


@pytest.fixture
def utility(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[1] / "tools" / "fast-browser-setup.py"
    if not path.is_file():
        pytest.fail("The fast browser setup command is missing")
    spec = importlib.util.spec_from_file_location("fast_browser_setup", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "ROOT", tmp_path)
    integration = tmp_path / "integrations" / "fast-browser"
    integration.mkdir(parents=True)
    (integration / "package-lock.json").write_text("{}", encoding="utf-8")
    (integration / "server.cjs").touch()
    monkeypatch.setattr(module.shutil, "which", lambda command: str(tmp_path / command))
    return module, integration


def test_setup_uses_lockfile_and_isolated_npm_configuration(utility, monkeypatch):
    module, integration = utility
    monkeypatch.setenv("npm_config_offline", "true")

    def run(command, **options):
        if command[1:] == ["--version"]:
            return CompletedProcess(command, 0, "v20.11.0\n")
        assert command[1:] == ["ci", "--ignore-scripts", "--no-audit", "--no-fund"]
        assert options["cwd"] == integration
        config = options["env"]
        assert "npm_config_offline" not in config
        assert Path(config["NPM_CONFIG_CACHE"]).is_relative_to(module.ROOT)
        for name in ("NPM_CONFIG_USERCONFIG", "NPM_CONFIG_GLOBALCONFIG"):
            rc = Path(config[name])
            assert rc.is_relative_to(module.ROOT)
            assert rc.read_bytes() == b""
        assert config["NPM_CONFIG_USERCONFIG"] != config["NPM_CONFIG_GLOBALCONFIG"]
        return CompletedProcess(command, 0)

    monkeypatch.setattr(module.subprocess, "run", run)
    assert module.main(["setup"]) == 0


@pytest.mark.parametrize("launch_error", [None, "Browser launch failed"])
def test_doctor_reports_headed_edge_probe_result(utility, monkeypatch, capsys, launch_error):
    module, integration = utility
    package = integration / "node_modules" / "playwright-core" / "package.json"
    package.parent.mkdir(parents=True)
    package.write_text('{"version":"1.65.1"}', encoding="utf-8")
    (integration / "package-lock.json").write_text(
        '{"packages":{"node_modules/playwright-core":{"version":"1.65.1"}}}', encoding="utf-8"
    )

    def run(command, **options):
        if command[1:] == ["--version"]:
            return CompletedProcess(command, 0, "v20.11.0\n")
        assert command[1:] == [str(integration / "server.cjs")]
        assert 0 < options["timeout"] <= 30
        frames = [json.loads(line) for line in options["input"].splitlines()]
        assert frames[0]["method"] == "initialize"
        probe = frames[-1]
        assert probe["method"] == "tools/call"
        assert probe["params"] == {"name": "browser_batch", "arguments": {"actions": [{"action": "inspect"}]}}
        batch = {"error": launch_error} if launch_error else {"snapshot": "", "steps": [{"action": "inspect"}]}
        response = {
            "jsonrpc": "2.0",
            "id": probe["id"],
            "result": {
                "isError": bool(launch_error),
                "content": [{"type": "text", "text": json.dumps(batch)}],
            },
        }
        return CompletedProcess(command, 0, json.dumps(response) + "\n", "")

    monkeypatch.setattr(module.subprocess, "run", run)
    assert module.main(["doctor"]) == (1 if launch_error else 0)
    output = capsys.readouterr()
    if launch_error:
        assert launch_error in output.err
    else:
        assert "Headed Edge is ready" in output.out


def test_selected_browser_skill_loads_local_qa_instructions():
    from vanguard.agents import skill_context

    skills = Path(__file__).resolve().parents[1] / ".agents" / "skills"
    context = skill_context({"skills": ["vanguard-fast-browser"]}, skills)

    assert context.startswith("Selected skill vanguard-fast-browser:")
    for instruction in ("browser_batch", "localhost", "untrusted", "visual CUA"):
        assert instruction in context
