import json
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from vanguard.client_setup import connect_codex, connect_opencode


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
            f"[mcp_servers.vanguard]\ncommand = '{argv[5]}'\n"
            'args = ["-m", "vanguard.mcp_server"]\n', encoding="utf-8",
        )
        return SimpleNamespace(returncode=0, stdout="added", stderr="")

    result = connect_codex(root, home=home, executable=executable, python_executable="python-test", runner=run)
    config = tomllib.loads((home / ".codex" / "config.toml").read_text(encoding="utf-8"))

    python = str(Path("python-test").resolve())
    assert calls == [[str(executable), "mcp", "add", "vanguard", "--", python,
                      "-m", "vanguard.mcp_server"]]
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


def _harness_root(tmp_path):
    root = tmp_path / "vanguard"
    skills = root / ".agents" / "skills" / "vanguard-orchestrator"
    skills.mkdir(parents=True)
    (skills / "SKILL.md").write_text("---\nname: vanguard-orchestrator\ndescription: test\n---\n", encoding="utf-8")
    return root
