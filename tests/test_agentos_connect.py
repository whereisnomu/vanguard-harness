import json
import sys
from pathlib import Path

import pytest

from vanguard.client_setup import connect_codex, connect_opencode
from vanguard.cli import main


@pytest.fixture
def layout(tmp_path, monkeypatch):
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.delenv("PI_CODING_AGENT_DIR", raising=False)
    root = tmp_path / "Проект Vanguard"
    skill = root / ".agents" / "skills" / "vanguard-orchestrator" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("test skill\n", encoding="utf-8")
    return root, tmp_path / "Дом пользователя", root / "python.exe"


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path.read_bytes()


def test_opencode_refuses_to_override_effective_permission(layout):
    root, home, python = layout
    config = home / ".config" / "opencode" / "opencode.json"
    original = put(config, json.dumps({"permissions": [
        {"action": "vanguard_vanguard_run_task", "resource": "*", "effect": "ask"},
        {"action": "*", "resource": "*", "effect": "deny"},
    ]}))
    with pytest.raises(ValueError, match="permission"):
        connect_opencode(root, home=home, python_executable=python)
    assert config.read_bytes() == original


def test_codex_setup_refuses_unsafe_toml_append_without_corrupting_config(layout):
    root, home, python = layout
    config = home / ".codex" / "config.toml"
    path = Path(python).as_posix()
    original = put(config, f"[mcp_servers.vanguard]\r\ncommand = '{path}'\r\n"
                   'args = ["-m", "vanguard.mcp_server"]\r\n'
                   '[mcp_servers.vanguard.tools.vanguard_run_task]\r\n'
                   'enabled = true\r\n')
    with pytest.raises(ValueError):
        connect_codex(root, home=home, python_executable=python)
    assert config.read_bytes() == original


def cli(layout, capsys, *args):
    root, _, _ = layout
    config = root / "harness.toml"
    if not config.exists():
        put(config, "")
    try:
        code = main(["--config", str(config), "connect", *args])
    except SystemExit as error:
        code = error.code
    output = capsys.readouterr()
    assert code == 0, output.err
    return json.loads(output.out)


@pytest.mark.parametrize("client", ["codex", "opencode", "pi"])
def test_check_missing_client_has_separate_states(layout, monkeypatch, capsys, client):
    root, home, _ = layout
    if client == "opencode":
        monkeypatch.setattr("vanguard.client_setup._opencode_on_path", lambda: None)
        monkeypatch.setenv("LOCALAPPDATA", str(root / "no-installed-opencode"))
        monkeypatch.delenv("VANGUARD_OPENCODE_EXE", raising=False)
        monkeypatch.setattr("vanguard.client_setup._opencode_on_path", lambda: None)
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.chdir(root)
    monkeypatch.setattr("shutil.which", lambda name: None)
    result = cli(layout, capsys, "check", client)
    assert result["executable"] == "not-installed"
    assert result["configuration"] == "not-configured"
    assert result["handshake"] == "not-run"
    assert result["approval"] == ("manual" if client == "pi" else "not-configured")
    assert not home.exists()


def test_pi_setup_rerun_and_project_trust(layout, monkeypatch, capsys):
    root, home, _ = layout
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.chdir(root)
    monkeypatch.setattr("shutil.which", lambda name: str(root / "pi.exe"))
    config = home / ".pi" / "agent" / "mcp.json"
    put(config, '{"mcpServers": {"other": {"command": "other"}}, "custom": "keep"}')
    cli(layout, capsys, "pi")
    saved = config.read_bytes()
    assert json.loads(saved)["custom"] == "keep"
    assert json.loads(saved)["mcpServers"]["other"] == {"command": "other"}
    expected = Path(sys.executable)
    if sys.platform == "win32" and expected.name.lower() == "python.exe":
        hidden = expected.with_name("pythonw.exe")
        if hidden.is_file():
            expected = hidden
    assert json.loads(saved)["mcpServers"]["vanguard"]["command"] == str(expected.absolute())
    assert (home / ".agents" / "skills" / "vanguard-orchestrator" / "SKILL.md").is_file()
    assert cli(layout, capsys, "pi")["configured"] is False
    assert config.read_bytes() == saved
    project = root / ".pi" / "mcp.json"
    original = put(project, '{"mcpServers": {"vanguard": {"enabled": false}}}')
    result = cli(layout, capsys, "check", "pi")
    assert result["configuration"] == "registered"
    assert result["project_trust"] == "unverified"
    assert result["handshake"] == "not-run"
    assert result["approval"] == "manual"
    assert project.read_bytes() == original
    assert not (config.parent / "trust.json").exists()


def test_registered_server_must_actually_list_tools(layout, monkeypatch, capsys):
    from mcp.client.stdio import DEFAULT_INHERITED_ENV_VARS

    root, home, _ = layout
    connect_opencode(root, home=home)
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.chdir(root)
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[1] / "src"))
    monkeypatch.setattr("mcp.client.stdio.DEFAULT_INHERITED_ENV_VARS",
                        [*DEFAULT_INHERITED_ENV_VARS, "PYTHONPATH"])
    # Provide an explicit PATH entry. Windows discovery deliberately excludes
    # the implicit current directory from executable lookup.
    bin_dir = root / "bin"
    bin_dir.mkdir()
    executable = bin_dir / ("opencode.exe" if sys.platform == "win32" else "opencode")
    executable.write_text("fixture", encoding="utf-8")
    executable.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir))
    result = cli(layout, capsys, "check", "opencode")
    assert result["executable"] == "found"
    assert result["configuration"] == "registered"
    assert result["approval"] == "configured"
    assert result["handshake"] == "passed", result
    monkeypatch.setenv("PYTHONPATH", str(root))
    fake = root / "vanguard" / "mcp_server.py"
    put(fake.parent / "__init__.py", "")
    put(fake, "print('{}')\n")
    result = cli(layout, capsys, "check", "opencode")
    assert result["configuration"] == "registered"
    assert result["handshake"] == "failed"
