import json
import os
import time
import pytest

from vanguard.process import git


def make_run(tmp_path, name, *, status="complete", age=0):
    repo = tmp_path / "repo"
    if not repo.exists():
        repo.mkdir()
        git(repo, "init")
        git(repo, "config", "user.name", "Cleanup Test")
        git(repo, "config", "user.email", "cleanup@example.invalid")
        (repo / "Cargo.toml").write_text('[package]\nname = "test"\nversion = "0.1.0"\n')
        (repo / ".gitignore").write_text("target/\n*.local\n")
        git(repo, "add", ".")
        git(repo, "commit", "-m", "initial")
    root = repo / ".vanguard" / "runs" / name
    root.mkdir(parents=True)
    integration = root / "integration"
    branch = f"vanguard/{name}/integration"
    git(repo, "worktree", "add", "-b", branch, str(integration), "HEAD")
    state = {"run_id": name, "repo": str(repo), "status": status,
             "integration_branch": branch, "integration_path": str(integration), "tasks": {}}
    snapshot = root / "state.json"
    snapshot.write_text(json.dumps(state), encoding="utf-8")
    stamp = time.time() - age * 86400
    os.utime(snapshot, (stamp, stamp))
    return repo, root, integration, state


def cargo_target(worktree):
    target = worktree / "target"
    target.mkdir()
    (target / ".rustc_info.json").write_text("{}")
    (target / "debug").mkdir()
    (target / "debug" / "output").write_text("generated")
    return target


def test_completed_run_removes_only_generated_target(tmp_path):
    from vanguard.run_cleanup import cleanup_completed_run

    repo, root, worktree, state = make_run(tmp_path, "current")
    target = cargo_target(worktree)
    report = cleanup_completed_run(repo, root, state)
    assert not target.exists()
    assert worktree.exists()
    assert str(target) in report["removed_targets"]
    assert (root / "cleanup.json").exists()


@pytest.mark.parametrize("status", ["paused", "running", "interrupted"])
def test_unfinished_runs_are_untouched(tmp_path, status):
    from vanguard.run_cleanup import cleanup_completed_run

    repo, root, worktree, state = make_run(tmp_path, "current", status=status)
    target = cargo_target(worktree)
    cleanup_completed_run(repo, root, state)
    assert target.exists()


def test_failed_run_keeps_worktrees_but_cleans_generated_target(tmp_path):
    from vanguard.run_cleanup import cleanup_completed_run

    repo, root, worktree, state = make_run(tmp_path, "current", status="failed")
    target = cargo_target(worktree)
    cleanup_completed_run(repo, root, state)
    assert worktree.exists()
    assert not target.exists()


def test_dirty_and_unrecognized_targets_are_preserved(tmp_path):
    from vanguard.run_cleanup import cleanup_completed_run

    repo, root, worktree, state = make_run(tmp_path, "current")
    target = cargo_target(worktree)
    (worktree / "Cargo.toml").write_text("user changes")
    cleanup_completed_run(repo, root, state)
    assert target.exists()
    git(worktree, "restore", "Cargo.toml")
    (target / ".rustc_info.json").unlink()
    cleanup_completed_run(repo, root, state)
    assert target.exists()


def test_old_clean_worktree_removed_but_branch_and_evidence_retained(tmp_path):
    from vanguard.run_cleanup import cleanup_completed_run

    repo, old, worktree, old_state = make_run(tmp_path, "old", age=20)
    (old / "evidence.json").write_text("{}")
    cargo_target(worktree)
    _, current, _, state = make_run(tmp_path, "current")
    report = cleanup_completed_run(repo, current, state, keep=1, min_age_days=7)
    assert not worktree.exists()
    assert str(worktree) in report["removed_worktrees"]
    assert git(repo, "rev-parse", old_state["integration_branch"])
    assert (old / "evidence.json").exists()
    assert (old / "state.json").exists()
    record = json.loads((old / "cleanup.json").read_text())["worktree_records"][0]
    assert record["branch"] == old_state["integration_branch"]
    assert record["head"] == git(repo, "rev-parse", old_state["integration_branch"])
    cleanup_completed_run(repo, current, state, keep=1, min_age_days=7)
    assert json.loads((old / "cleanup.json").read_text())["worktree_records"][0] == record


def test_old_worktree_with_ignored_user_file_is_preserved(tmp_path):
    from vanguard.run_cleanup import cleanup_completed_run

    repo, old, worktree, _ = make_run(tmp_path, "old", age=20)
    cargo_target(worktree)
    (worktree / "notes.local").write_text("user data")
    _, current, _, state = make_run(tmp_path, "current")
    cleanup_completed_run(repo, current, state, keep=1, min_age_days=7)
    assert worktree.exists()
    assert (worktree / "notes.local").exists()


def test_target_with_unrecognized_root_files_is_preserved(tmp_path):
    from vanguard.run_cleanup import cleanup_completed_run

    repo, root, worktree, state = make_run(tmp_path, "current")
    target = cargo_target(worktree)
    (target / "notes.txt").write_text("user data")
    cleanup_completed_run(repo, root, state)
    assert (target / "notes.txt").exists()


def test_git_locked_worktree_is_untouched(tmp_path):
    from vanguard.run_cleanup import cleanup_completed_run

    repo, root, worktree, state = make_run(tmp_path, "current")
    target = cargo_target(worktree)
    git(repo, "worktree", "lock", str(worktree))
    cleanup_completed_run(repo, root, state)
    assert target.exists()


@pytest.mark.parametrize("fail_cleanup", [False, True])
def test_runner_cleans_after_success_and_preserves_success_on_error(tmp_path, monkeypatch, fail_cleanup):
    from vanguard.runner import Orchestrator

    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init")
    (repo / "README.md").write_text("original")
    (repo / "Cargo.toml").write_text('[package]\nname = "test"\nversion = "0.1.0"\n')
    (repo / ".gitignore").write_text("target/\n")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@localhost", "commit", "-m", "initial")
    plan = {"version": 1, "name": "Cleanup", "spec": "Write a file.",
            "tasks": [{"id": "one", "title": "one", "prompt": "Write one.txt",
                       "depends_on": [], "paths": ["one.txt"],
                       "checks": [["{python}", "-c", "from pathlib import Path; assert Path('one.txt').exists()"]]}],
            "integration_checks": [["{python}", "-c",
                "from pathlib import Path; p=Path('target'); p.mkdir(exist_ok=True); "
                "(p / '.rustc_info.json').write_text('{}')"]]}

    def worker(task, directory, context):
        (directory / "one.txt").write_text("ok")
        return {"summary": "done"}

    def fail_cleanup_fn(*args, **kwargs):
        raise OSError("simulated cleanup failure")

    if fail_cleanup:
        monkeypatch.setattr("vanguard.runner.cleanup_completed_run", fail_cleanup_fn)
    result = Orchestrator(repo, plan, tmp_path / "run", worker=worker).execute()
    assert result["status"] == "complete"
    if fail_cleanup:
        assert "simulated cleanup failure" in result["cleanup_error"]
    else:
        assert result["cleanup"]["removed_targets"]


def test_recent_and_locked_runs_are_preserved(tmp_path):
    from vanguard.coordination import FileLock
    from vanguard.run_cleanup import cleanup_completed_run

    repo, old, worktree, _ = make_run(tmp_path, "old", age=20)
    _, recent, recent_tree, _ = make_run(tmp_path, "recent", age=1)
    _, current, _, state = make_run(tmp_path, "current")
    with FileLock(old / "run.lock"):
        cleanup_completed_run(repo, current, state, keep=1, min_age_days=7)
    assert worktree.exists()
    assert recent_tree.exists()
