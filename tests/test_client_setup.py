import json
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from vanguard.client_setup import check_connection, connect_codex, connect_opencode, connect_pi


def test_codex_automatic_routing_preserves_global_instructions_and_is_idempotent(tmp_path):
    from vanguard.codex_routing import install_routing

    codex = tmp_path / ".codex"
    codex.mkdir()
    base = codex / "AGENTS.md"
    base.write_text("Existing guidance.\n", encoding="utf-8")
    first = install_routing(codex)
    content = base.read_text(encoding="utf-8")
    assert content.startswith("Existing guidance.\n")
    assert "vanguard_prepare_task" in content
    assert "vanguard_research_init" in content
    assert first["changed"]
    assert not install_routing(codex)["changed"]
    assert base.read_text(encoding="utf-8") == content


def test_codex_automatic_routing_targets_override_and_refuses_broken_markers(tmp_path):
    from vanguard.codex_routing import install_routing

    codex = tmp_path / ".codex"
    codex.mkdir()
    base = codex / "AGENTS.md"
    base.write_text("base\n", encoding="utf-8")
    override = codex / "AGENTS.override.md"
    override.write_text("override\n", encoding="utf-8")
    assert install_routing(codex)["path"] == str(override)
    assert base.read_text(encoding="utf-8") == "base\n"
    override.write_text("<!-- vanguard:automatic-routing:start -->\nunfinished", encoding="utf-8")
    with pytest.raises(ValueError, match="markers"):
        install_routing(codex)
    assert override.read_text(encoding="utf-8").endswith("unfinished")


def test_connect_codex_registers_local_server_and_prompt_gates(tmp_path):
    root = _harness_root(tmp_path)
    home = tmp_path / "user"
    executable = tmp_path / "codex.exe"
    executable.touch()
    calls = []

    def run(argv, **options):
        calls.append(argv)
        config = Path(options["env"]["CODEX_HOME"]) / "config.toml"
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(
            f"[mcp_servers.vanguard]\ncommand = '{argv[-3]}'\n"
            'args = ["-m", "vanguard.mcp_server"]\n'
            '[mcp_servers.vanguard.env]\nVANGUARD_CLIENT_HINT = "codex"\n', encoding="utf-8",
        )
        return SimpleNamespace(returncode=0, stdout="added", stderr="")

    result = connect_codex(root, home=home, executable=executable, python_executable="python-test", runner=run)
    config = tomllib.loads((home / ".codex" / "config.toml").read_text(encoding="utf-8"))

    python = str(Path("python-test").resolve())
    assert calls == [[str(executable), "mcp", "add", "vanguard", "--env", "VANGUARD_CLIENT_HINT=codex", "--", python,
                      "-m", "vanguard.mcp_server"]]
    assert config["mcp_servers"]["vanguard"]["env"]["VANGUARD_CLIENT_HINT"] == "codex"
    assert config["mcp_servers"]["vanguard"]["tools"]["vanguard_run_task"]["approval_mode"] == "prompt"
    assert config["mcp_servers"]["vanguard"]["tools"]["vanguard_resume_task"]["approval_mode"] == "prompt"
    assert (home / ".agents" / "skills" / "vanguard-orchestrator" / "SKILL.md").is_file()
    assert result["client"] == "codex"


def test_connect_codex_refuses_a_different_server_with_the_same_name(tmp_path):
    root = _harness_root(tmp_path)
    home = tmp_path / "user"
    config = home / ".codex" / "config.toml"
    config.parent.mkdir(parents=True)
    config.write_text('[mcp_servers.vanguard]\ncommand = "other"\nargs = []\n', encoding="utf-8")

    with pytest.raises(ValueError, match="already configured"):
        connect_codex(root, home=home, executable="codex", python_executable="python")


def test_connect_codex_uses_platform_mcp_python(tmp_path):
    root = _harness_root(tmp_path)
    home = tmp_path / "user"
    executable = tmp_path / "codex.exe"
    executable.touch()
    python = tmp_path / "venv" / "Scripts" / "python.exe"
    pythonw = python.with_name("pythonw.exe")
    python.parent.mkdir(parents=True)
    python.touch()
    pythonw.touch()
    calls = []

    def run(argv, **options):
        calls.append(argv)
        config = Path(options["env"]["CODEX_HOME"]) / "config.toml"
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(
            f"[mcp_servers.vanguard]\ncommand = '{argv[argv.index('--') + 1]}'\n"
            'args = ["-m", "vanguard.mcp_server"]\n'
            '[mcp_servers.vanguard.env]\nVANGUARD_CLIENT_HINT = "codex"\n', encoding="utf-8",
        )
        return SimpleNamespace(returncode=0, stdout="added", stderr="")

    connect_codex(root, home=home, executable=executable,
                  python_executable=str(python), runner=run)

    expected = pythonw if sys.platform == "win32" else python
    assert calls[0][calls[0].index("--") + 1] == str(expected.resolve())


def test_connect_opencode_merges_global_stdio_server_permissions_and_skill(tmp_path):
    root = _harness_root(tmp_path)
    home = tmp_path / "user"
    config = home / ".config" / "opencode" / "opencode.json"
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps({"model": "test/provider", "mcp": {"servers": {"existing": {
        "type": "local", "command": ["existing-tool"],
    }}}}), encoding="utf-8")

    result = connect_opencode(root, home=home, python_executable="python-test")
    saved = json.loads(config.read_text(encoding="utf-8"))

    assert saved["model"] == "test/provider"
    assert saved["mcp"]["servers"]["existing"]["command"] == ["existing-tool"]
    assert saved["mcp"]["servers"]["vanguard"]["command"] == [
        str(Path("python-test").resolve()), "-m", "vanguard.mcp_server",
    ]
    assert saved["mcp"]["servers"]["vanguard"]["environment"]["VANGUARD_CLIENT_HINT"] == "opencode"
    assert {row["effect"] for row in saved["permissions"]
            if row["action"] == "vanguard_vanguard_run_task"} == {"ask"}
    assert (home / ".agents" / "skills" / "vanguard-orchestrator" / "SKILL.md").is_file()
    assert result["client"] == "opencode"


def test_client_keeps_virtual_environment_python_symlink(tmp_path):
    root = _harness_root(tmp_path)
    target = tmp_path / "system-python"
    target.touch()
    interpreter = tmp_path / "venv-python"
    try:
        interpreter.symlink_to(target)
    except OSError:
        pytest.skip("Symlink creation is unavailable")
    home = tmp_path / "user"
    connect_opencode(root, home=home, python_executable=interpreter)
    config = json.loads((home / ".config/opencode/opencode.json").read_text(encoding="utf-8"))
    assert config["mcp"]["servers"]["vanguard"]["command"][0] == str(interpreter.absolute())


def test_connect_installs_vg_alias_without_overwriting_local_changes(tmp_path, monkeypatch):
    root = _harness_root(tmp_path)
    (root / "pyproject.toml").touch()
    alias = root / ".agents" / "skills" / "vg" / "SKILL.md"
    alias.parent.mkdir()
    alias.write_text("---\nname: vg\ndescription: Vanguard alias\n---\n", encoding="utf-8")
    monkeypatch.setenv("VANGUARD_INSTALL", str(root))
    home = tmp_path / "user"
    result = connect_opencode(root, home=home, python_executable="python-test")
    installed = home / ".agents" / "skills" / "vg" / "SKILL.md"
    assert result["skills"]["vg"] == "installed"
    assert installed.read_bytes() == alias.read_bytes()
    installed.write_text("local changes", encoding="utf-8")
    result = connect_opencode(root, home=home, python_executable="python-test")
    assert result["skills"]["vg"] == "conflict"
    assert installed.read_text(encoding="utf-8") == "local changes"


def test_connect_opencode_refuses_jsonc_instead_of_destroying_comments(tmp_path):
    root = _harness_root(tmp_path)
    home = tmp_path / "user"
    config = home / ".config" / "opencode" / "opencode.jsonc"
    config.parent.mkdir(parents=True)
    config.write_text('{\n  // preserve this user comment\n  "model": "test/provider"\n}\n', encoding="utf-8")

    with pytest.raises(ValueError, match="JSONC"):
        connect_opencode(root, home=home, python_executable="python-test")


def test_reconnect_upgrades_legacy_pi_registration_without_overwriting_other_settings(tmp_path):
    root = _harness_root(tmp_path)
    home = tmp_path / "user"
    path = home / ".pi" / "agent" / "mcp.json"
    path.parent.mkdir(parents=True)
    python = str(Path("python-test").absolute())
    path.write_text(json.dumps({"mcpServers": {"vanguard": {
        "command": python, "args": ["-m", "vanguard.mcp_server"], "exposure": "direct",
    }, "other": {"command": "other"}}}), encoding="utf-8")
    assert connect_pi(root, home=home, python_executable=python)["configured"]
    saved = json.loads(path.read_text(encoding="utf-8"))["mcpServers"]
    assert saved["vanguard"]["env"]["VANGUARD_CLIENT_HINT"] == "pi"
    assert saved["other"] == {"command": "other"}
    assert not connect_pi(root, home=home, python_executable=python)["configured"]
    assert check_connection("pi", root, home=home, python_executable=python)["configuration"] == "registered"


def test_reconnect_upgrades_legacy_codex_without_rewriting_toml(tmp_path):
    root = _harness_root(tmp_path)
    home = tmp_path / "user"
    path = home / ".codex" / "config.toml"
    path.parent.mkdir(parents=True)
    python = str(Path("python-test").absolute())
    original = (f"# keep this comment\n[mcp_servers.vanguard]\ncommand = '{python}'\n"
                'args = ["-m", "vanguard.mcp_server"]\n')
    path.write_text(original, encoding="utf-8")
    result = connect_codex(root, home=home, python_executable=python)
    assert result["registered"]
    assert path.read_text(encoding="utf-8").startswith(original)
    config = tomllib.loads(path.read_text(encoding="utf-8"))
    assert config["mcp_servers"]["vanguard"]["env"]["VANGUARD_CLIENT_HINT"] == "codex"
    assert not connect_codex(root, home=home, python_executable=python)["registered"]


def test_codex_approval_conflict_preserves_legacy_registration(tmp_path):
    root = _harness_root(tmp_path)
    home = tmp_path / "user"
    path = home / ".codex" / "config.toml"
    path.parent.mkdir(parents=True)
    python = str(Path("python-test").absolute())
    original = (f"[mcp_servers.vanguard]\ncommand = '{python}'\n"
                'args = ["-m", "vanguard.mcp_server"]\n'
                '[mcp_servers.vanguard.tools.vanguard_run_task]\napproval_mode = "allow"\n')
    path.write_text(original, encoding="utf-8")
    with pytest.raises(ValueError, match="approval"):
        connect_codex(root, home=home, python_executable=python)
    assert path.read_text(encoding="utf-8") == original


@pytest.mark.skipif(sys.platform != "win32", reason="Windows interpreter names")
def test_codex_accepts_stdio_pythonw_in_same_environment(tmp_path):
    root = _harness_root(tmp_path)
    home = tmp_path / "user"
    scripts = tmp_path / "Scripts"
    scripts.mkdir()
    python = scripts / "python.exe"
    pythonw = scripts / "pythonw.exe"
    python.touch()
    pythonw.touch()
    path = home / ".codex" / "config.toml"
    path.parent.mkdir(parents=True)
    path.write_text(f"[mcp_servers.vanguard]\ncommand = '{pythonw}'\n"
                    'args = ["-m", "vanguard.mcp_server"]\n', encoding="utf-8")
    assert check_connection("codex", root, home=home, python_executable=python)["configuration"] == "registered"
    connect_codex(root, home=home, python_executable=python)
    assert tomllib.loads(path.read_text(encoding="utf-8"))["mcp_servers"]["vanguard"]["command"] == str(pythonw)


def _harness_root(tmp_path):
    root = tmp_path / "vanguard"
    skills = root / ".agents" / "skills" / "vanguard-orchestrator"
    skills.mkdir(parents=True)
    (skills / "SKILL.md").write_text("---\nname: vanguard-orchestrator\ndescription: test\n---\n", encoding="utf-8")
    return root
