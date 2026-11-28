import json
import sys
from types import SimpleNamespace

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


def test_git_parses_paths_from_stdout_without_stderr_warnings(tmp_path, monkeypatch):
    import vanguard.process as process

    warning = "warning: in the working copy of 'README.md', LF will be replaced by CRLF\n"
    observed = {}
    monkeypatch.setattr(process, "run", lambda *args, **kwargs: {
        "code": 0, "output": warning + "README.md\0", "timeout": False, "seconds": 0.01})

    def fake_run(*args, **kwargs):
        observed.update(kwargs)
        return SimpleNamespace(returncode=0, stdout="README.md\0", stderr=warning)

    monkeypatch.setattr(process.subprocess, "run", fake_run)

    assert process.git(tmp_path, "diff", "--name-only", "-z") == "README.md\0"
    assert observed["stdin"] == process.subprocess.DEVNULL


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
