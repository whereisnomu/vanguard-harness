import io
import json
import shutil
import sys
from pathlib import Path

import pytest

from vanguard import cli, client_sessions, client_setup, launcher

_real_which = shutil.which


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    monkeypatch.setattr(client_setup, "_WINDOWS", True)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local App Data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("PATH", "")
    monkeypatch.delenv("VANGUARD_OPENCODE_EXE", raising=False)
    monkeypatch.setattr(client_setup.shutil, "which", lambda _: None)
    monkeypatch.setattr(cli, "config", lambda _: ({}, tmp_path))
    return tmp_path / "Local App Data/Programs/ai.opencode.desktop/resources/opencode-cli.exe"


def test_connect_finds_installed_desktop_without_path(desktop, capsys):
    desktop.parent.mkdir(parents=True)
    desktop.touch()
    assert cli.main(["connect", "check", "opencode"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["executable"] == "found"
    assert result["executable_source"] == "windows-desktop"
    assert Path(result["executable_path"]) == desktop
    assert result["configuration"] == "not-configured"
    assert not Path(result["config"]).exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows executable search")
def test_implicit_current_directory_is_not_path(desktop, tmp_path, monkeypatch):
    cwd = tmp_path / "Untrusted Project"
    cwd.mkdir()
    (cwd / "opencode.exe").touch()
    monkeypatch.chdir(cwd)
    monkeypatch.setattr(shutil, "which", _real_which)
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath", raising=False)
    actual_path = tmp_path / "Actual PATH"
    actual_path.mkdir()
    expected = actual_path / "opencode.exe"
    expected.touch()
    monkeypatch.setenv("PATH", str(actual_path))
    result = client_setup.check_connection("opencode", root=tmp_path)
    assert result["executable_source"] == "path"
    assert Path(result["executable_path"]) == expected


def test_connect_help_documents_override_and_desktop_location(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["connect", "check", "--help"])
    assert exc.value.code == 0
    output = capsys.readouterr().out
    assert "VANGUARD_OPENCODE_EXE" in output
    assert "%LOCALAPPDATA%/Programs/ai.opencode.desktop/resources/opencode-cli.exe" in output


@pytest.mark.parametrize(("on_path", "override", "installed", "status", "source"), [
    (True, "file", True, "found", "path"),
    (True, "missing", True, "found", "path"),
    (False, "file", True, "found", "environment"),
    (False, "missing", True, "invalid-override", None),
    (False, "directory", True, "invalid-override", None),
    (False, "relative", True, "invalid-override", None),
    (False, "empty", True, "invalid-override", None),
    (False, None, False, "not-installed", None),
])
def test_open_code_resolution_order(desktop, tmp_path, monkeypatch, on_path, override, installed, status, source):
    override_path = tmp_path / "Override With Spaces.exe"
    path_dir = tmp_path / "Path Tools"
    path_exe = path_dir / "opencode.exe"
    if on_path:
        path_dir.mkdir()
        path_exe.touch()
        monkeypatch.setenv("PATH", str(path_dir))
    if override:
        if override == "file":
            override_path.touch()
        elif override == "directory":
            override_path.mkdir()
        value = {"relative": override_path.name, "empty": ""}.get(override, str(override_path))
        monkeypatch.setenv("VANGUARD_OPENCODE_EXE", value)
    if installed:
        desktop.parent.mkdir(parents=True)
        desktop.touch()
    result = client_setup.check_connection("opencode", root=tmp_path)
    assert result["executable"] == status
    assert result["executable_source"] == source
    expected = {"path": path_exe, "environment": override_path}.get(source)
    assert result["executable_path"] == (str(expected) if expected else None)
    if status == "invalid-override":
        assert "VANGUARD_OPENCODE_EXE" in result["next"]


def test_desktop_list_and_launcher_use_metadata_only(desktop, tmp_path, monkeypatch, capsys):
    desktop.parent.mkdir(parents=True)
    desktop.touch()
    repo = tmp_path / "Current Project"
    other = tmp_path / "Other Project"
    monkeypatch.setattr(client_sessions, "_git_root", lambda _: repo)
    requests = []

    class Process:
        returncode = 0

        def __init__(self):
            replies = [
                {"protocolVersion": 1, "agentCapabilities": {"sessionCapabilities": {"list": {}}}},
                {"sessions": [{"sessionId": "ses_here", "cwd": str(repo)},
                              {"sessionId": "ses_elsewhere", "cwd": str(other)}]},
            ]
            self.stdout = io.BytesIO(b"".join(
                (json.dumps({"jsonrpc": "2.0", "id": idx, "result": reply}) + "\n").encode()
                for idx, reply in enumerate(replies)
            ))

            class Stdin(io.BytesIO):
                def write(self, data):
                    requests.append(json.loads(data))
                    return super().write(data)

            self.stdin = Stdin()

        def wait(self, timeout=None):
            return 0

        def kill(self):
            pytest.fail("unexpected ACP termination")

    def spawn(argv, **kwargs):
        assert argv == [str(desktop), "acp"]
        assert kwargs["cwd"] == str(repo)
        assert kwargs["shell"] is False
        return Process()

    monkeypatch.setattr(client_sessions.subprocess, "Popen", spawn)
    monkeypatch.setattr(client_sessions, "_run_process", lambda *a: pytest.fail("unexpected OpenCode export"))
    answers = iter(["9", str(repo), "opencode", "", "0"])
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))
    assert launcher.menu({}, tmp_path) == 0
    # The menu wraps the exact same listing command used by the standalone CLI.
    output = capsys.readouterr().out
    current, _ = json.JSONDecoder().raw_decode(output[output.index("{"):])
    assert current["status"] == "ok"
    assert current["executable_source"] == "windows-desktop"
    assert [row["id"] for row in current["sessions"]] == ["opencode:ses_here"]
    assert cli.main(["sessions", "list", "--client", "opencode", "--repo", str(repo), "--all-projects"]) == 0
    broad = json.loads(capsys.readouterr().out)
    assert broad["status"] == "ok"
    assert broad["executable_source"] == "windows-desktop"
    assert len(broad["sessions"]) == 2
    assert [request["method"] for request in requests] == ["initialize", "session/list"] * 2
    assert requests[0]["params"]["clientCapabilities"]["fs"] == {"readTextFile": False, "writeTextFile": False}
    assert requests[1]["params"] == {"cwd": str(repo)}
    assert requests[3]["params"] == {}


def test_launcher_does_not_prompt_for_content_when_discovery_fails(desktop, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(client_sessions, "_git_root", lambda _: tmp_path)
    monkeypatch.setenv("VANGUARD_OPENCODE_EXE", str(desktop))
    answers = iter(["9", str(tmp_path), "opencode", "0"])
    monkeypatch.setattr("builtins.input", lambda prompt: (
        pytest.fail("unexpected prompt for content") if "ID" in prompt else next(answers)
    ))
    assert launcher.menu({}, tmp_path) == 0
    assert '"status": "invalid-override"' in capsys.readouterr().out
