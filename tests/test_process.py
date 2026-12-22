import json
import sys
from types import SimpleNamespace

import pytest

from vanguard import process
from vanguard.process import git, git_snapshot, run


def test_run_can_launch_with_a_minimal_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("VANGUARD_TEST_SECRET", "must-not-leak")
    script = ("import json, os; print(json.dumps({'secret': os.getenv('VANGUARD_TEST_SECRET'), "
              "'safe': os.getenv('VANGUARD_TEST_SAFE'), 'path': bool(os.getenv('PATH'))}))")

    result = run([sys.executable, "-c", script], tmp_path, env={"VANGUARD_TEST_SAFE": "yes"},
                 inherit_env=False)

    assert result["code"] == 0
    env = json.loads(result["output"])
    assert env == {"secret": None, "safe": "yes", "path": True}


@pytest.mark.parametrize(("platform", "expected"), [("win32", 0x08000000), ("linux", None)])
def test_run_uses_background_console_policy(tmp_path, monkeypatch, platform, expected):
    observed = {}

    def fake_popen(argv, **kwargs):
        observed.update(kwargs)
        return SimpleNamespace(poll=lambda: 0, wait=lambda timeout: 0, returncode=0)

    monkeypatch.setattr(process.sys, "platform", platform)
    monkeypatch.setattr(process.subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    monkeypatch.setattr(process.subprocess, "Popen", fake_popen)

    assert run(["worker"], tmp_path)["code"] == 0
    assert observed.get("creationflags") == expected


def test_windows_timeout_terminates_process_tree_without_a_console(tmp_path, monkeypatch):
    observed_flags = []
    stopped = []

    def wait(timeout=None):
        return 0

    def fake_run(argv, **kwargs):
        assert argv == ["taskkill", "/PID", "123", "/T", "/F"]
        observed_flags.append(kwargs.get("creationflags"))
        stopped.append(True)

    monkeypatch.setattr(process, "os", SimpleNamespace(name="nt", environ=process.os.environ))
    monkeypatch.setattr(process.sys, "platform", "win32")
    monkeypatch.setattr(process.subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    monkeypatch.setattr(process.subprocess, "Popen", lambda *a, **kw: SimpleNamespace(
        pid=123, poll=lambda: 0 if stopped else None, wait=wait, returncode=0))
    monkeypatch.setattr(process.subprocess, "run", fake_run)

    assert run(["worker"], tmp_path, timeout=1)["code"] == 124
    assert observed_flags == [0x08000000]


def test_git_parses_paths_from_stdout_without_stderr_warnings(tmp_path, monkeypatch):
    warning = "warning: in the working copy of 'README.md', LF will be replaced by CRLF\n"
    observed = {}
    monkeypatch.setattr(process, "run", lambda *args, **kwargs: {
        "code": 0, "output": warning + "README.md\0", "timeout": False, "seconds": 0.01})

    def fake_run(*args, **kwargs):
        observed.update(kwargs)
        return SimpleNamespace(returncode=0, stdout="README.md\0", stderr=warning)

    monkeypatch.setattr(process.subprocess, "run", fake_run)
    monkeypatch.setattr(process.sys, "platform", "win32")
    monkeypatch.setattr(process.subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)

    assert process.git(tmp_path, "diff", "--name-only", "-z") == "README.md\0"
    assert observed["stdin"] == process.subprocess.DEVNULL
    assert observed.get("creationflags") == 0x08000000


def test_metadata_git_commands_use_background_console_policy(tmp_path, monkeypatch):
    from vanguard import evaluation, evaluation_replay

    observed = []
    flag = 0x08000000

    def fake_run(argv, **kwargs):
        observed.append(kwargs)
        stdout = "" if kwargs.get("text") else b""
        return SimpleNamespace(returncode=0, stdout=stdout, stderr="" if kwargs.get("text") else b"")

    monkeypatch.setattr(process.sys, "platform", "win32")
    monkeypatch.setattr(process.subprocess, "CREATE_NO_WINDOW", flag, raising=False)
    monkeypatch.setattr(process.subprocess, "run", fake_run)

    assert evaluation.git_bytes(tmp_path, "status") == b""
    assert evaluation_replay._run_git(tmp_path, "status")["code"] == 0
    assert [call.get("creationflags") for call in observed] == [flag, flag]


def test_git_snapshot_records_machine_readable_worktree_identity(tmp_path):
    git(tmp_path, "init", "-b", "main")
    (tmp_path / "README.md").write_text("snapshot\n", encoding="utf-8")
    git(tmp_path, "add", "README.md")
    git(tmp_path, "-c", "user.name=Test", "-c", "user.email=test@localhost", "commit", "-m", "initial")

    snapshot = git_snapshot(tmp_path)

    assert snapshot["worktree"] == tmp_path.resolve().as_posix()
    assert snapshot["root"] == tmp_path.resolve().as_posix()
    assert snapshot["branch"] == "main"
    assert len(snapshot["head"]) == 40
    assert "# branch.head main" in snapshot["status"]
    assert "worktree " in snapshot["worktrees"]
