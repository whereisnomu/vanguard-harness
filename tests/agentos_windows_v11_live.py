"""Opt in with VANGUARD_AGENTOS_WINDOWS_LIVE=1; pytest -rP shows only aggregate results.

Uses the installed Desktop executable with isolated config and application data.
No live show/export, session creation, or registration command is run.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from vanguard import cli, client_sessions

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or os.environ.get("VANGUARD_AGENTOS_WINDOWS_LIVE") != "1",
    reason="opt in on Windows with VANGUARD_AGENTOS_WINDOWS_LIVE=1",
)


def _cli_report(capsys, argv):
    code = cli.main(argv)
    output = capsys.readouterr()
    try:
        return code, json.loads(output.out)
    except ValueError:
        raise AssertionError("Vanguard did not return a JSON report") from None


def test_installed_desktop_metadata_only(tmp_path, monkeypatch, capsys):
    repo = cli.ROOT
    local_appdata = os.environ.get("LOCALAPPDATA")
    assert local_appdata, "LOCALAPPDATA is required for Desktop discovery"
    desktop = Path(local_appdata) / "Programs/ai.opencode.desktop/resources/opencode-cli.exe"
    assert desktop.is_file(), "OpenCode Desktop installation not found"

    monkeypatch.delenv("VANGUARD_OPENCODE_EXE", raising=False)
    # Keep Git available but remove OpenCode from PATH so the product must find Desktop.
    git = client_sessions.shutil.which("git")
    assert git, "Git is required for project scope"
    system_root = Path(os.environ["SystemRoot"])
    monkeypatch.setenv("PATH", os.pathsep.join([str(Path(git).parent), str(system_root / "System32")]))
    monkeypatch.setenv("NoDefaultCurrentDirectoryInExePath", "1")
    monkeypatch.chdir(repo)
    for key in ("OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_CONTENT", "OPENCODE_DB"):
        monkeypatch.delenv(key, raising=False)
    for key in ("HOME", "USERPROFILE", "APPDATA", "OPENCODE_TEST_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
                "XDG_STATE_HOME", "XDG_CACHE_HOME"):
        isolated = tmp_path / key
        isolated.mkdir()
        monkeypatch.setenv(key, str(isolated))
    for key in ("OPENCODE_DISABLE_AUTOUPDATE", "OPENCODE_DISABLE_DEFAULT_PLUGINS",
                "OPENCODE_DISABLE_PROJECT_CONFIG", "OPENCODE_DISABLE_MODELS_FETCH"):
        monkeypatch.setenv(key, "1")

    # Seed registration only in the fixture, then measure the read-only commands.
    config_dir = tmp_path / "XDG_CONFIG_HOME"
    registration = config_dir / "opencode/opencode.json"
    registration.parent.mkdir()
    registration.write_text(json.dumps({
        "mcp": {"servers": {"vanguard": {
            "type": "local", "command": [str(Path(sys.executable).resolve()), "-m", "vanguard.mcp_server"],
            "cwd": str(repo), "protocol": "legacy", "codemode": False,
        }}},
        "permissions": [
            {"action": f"vanguard_{name}", "resource": "*", "effect": "ask"}
            for name in ("vanguard_run_task", "vanguard_resume_task")
        ],
    }), encoding="utf-8")

    def config_snapshot():
        return (registration.read_bytes(),
                {p.relative_to(config_dir): p.stat().st_mtime_ns for p in config_dir.rglob("*")})

    before = config_snapshot()
    code, connection = _cli_report(capsys, ["connect", "check", "opencode"])
    assert code == 0
    assert connection["executable"] == "found"
    assert connection.get("executable_source") == "windows-desktop"
    assert Path(connection["executable_path"]) == desktop
    assert connection["configuration"] == "registered"
    assert connection["approval"] == "configured"
    assert connection["handshake"] == "passed"

    # Shield the real installation's LocalAppData once discovery has been validated.
    # The binary is still launched from its real installed path by product code.
    child_env = {**os.environ, "LOCALAPPDATA": str(tmp_path / "LocalAppData")}
    version = subprocess.run([str(desktop), "--version"], cwd=repo, capture_output=True,
                             check=False, timeout=15, env=child_env)
    assert version.returncode == 0, "OpenCode Desktop version check failed"
    if version.stdout.strip().removeprefix(b"opencode v") != b"2.5.1":
        pytest.fail("This release smoke requires OpenCode Desktop 2.5.1", pytrace=False)

    commands = []
    spawn = subprocess.Popen

    class AuditedStdin:
        def __init__(self, stream, methods):
            self.stream = stream
            self.methods = methods

        def write(self, data):
            request = json.loads(data)
            method = request.get("method")
            if method not in {"initialize", "session/list"}:
                pytest.fail("ACP attempted a non-metadata method", pytrace=False)
            self.methods.append(method)
            return self.stream.write(data)

        def __getattr__(self, name):
            return getattr(self.stream, name)

    class AuditedProcess:
        def __init__(self, process, methods):
            self.process = process
            self.stdin = AuditedStdin(process.stdin, methods)

        def __getattr__(self, name):
            return getattr(self.process, name)

    def audited_spawn(argv, *args, **kwargs):
        if Path(argv[0]).name.lower() in {"git", "git.exe"}:
            assert list(argv[1:]) == ["rev-parse", "--show-toplevel"]
            return spawn(argv, *args, **kwargs)
        assert list(argv) == [str(desktop), "acp"], "Only the installed OpenCode ACP command is permitted"
        assert kwargs["shell"] is False
        process = spawn(argv, *args, **kwargs, env=child_env)
        methods = []
        commands.append(methods)
        return AuditedProcess(process, methods)

    monkeypatch.setattr(subprocess, "Popen", audited_spawn)
    report = {"version": "2.5.1", "connect": "passed", "scopes": []}
    for scope, flags in (("current-project", []), ("all-projects-metadata", ["--all-projects"])):
        code, result = _cli_report(capsys, ["sessions", "list", "--client", "opencode", "--repo", str(repo), *flags])
        assert result["status"] == "ok"
        assert code == 0
        assert result["scope"] == scope
        assert result["executable_source"] == "windows-desktop"
        assert result["read_only"] is True
        report["scopes"].append({"scope": scope, "count": len(result["sessions"]), "outcome": "passed"})
    assert commands == [["initialize", "session/list"], ["initialize", "session/list"]]
    assert config_snapshot() == before, "The isolated configuration changed during read-only checks"
    report.update(content_endpoints="not-used", config_writes="none-observed")
    print(json.dumps(report))
