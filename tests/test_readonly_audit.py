from vanguard.launcher import prepare_request
import pytest

from vanguard.process import git


def test_audit_accepts_dirty_tree_without_changing_git_or_source_and_detects_drift(tmp_path):
    repo = tmp_path / "project"
    repo.mkdir()
    (repo / "tracked.txt").write_text("base\n", encoding="utf-8")
    (repo / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
    git(repo, "init", "-b", "main")
    git(repo, "add", "tracked.txt")
    git(repo, "-c", "user.name=test", "-c", "user.email=test@example.com", "commit", "-m", "base")
    (repo / "tracked.txt").write_text("staged\n", encoding="utf-8")
    git(repo, "add", "tracked.txt")
    (repo / "tracked.txt").write_text("unstaged\n", encoding="utf-8")
    (repo / "новый файл.txt").write_text("untracked\n", encoding="utf-8")
    head_before = git(repo, "rev-parse", "HEAD")
    index_before = git(repo, "write-tree")
    bytes_before = {p.name: p.read_bytes() for p in repo.iterdir() if p.is_file() and p.name != ".git"}

    result = prepare_request(repo, "inspect", tmp_path / "jobs", planner=None, mode="audit")

    assert result["execution_allowed"] is False
    assert result["snapshot_id"]
    assert result["head"] == head_before
    assert result["fingerprint"]
    assert git(repo, "rev-parse", "HEAD") == head_before
    assert git(repo, "write-tree") == index_before
    assert {p.name: p.read_bytes() for p in repo.iterdir() if p.is_file() and p.name != ".git"} == bytes_before
    (repo / ".env").write_text("private\n", encoding="utf-8")
    (repo / "ignored.txt").write_text("ignored\n", encoding="utf-8")
    from vanguard.audit_snapshot import create_snapshot
    assert create_snapshot(repo)["fingerprint"] == result["fingerprint"]
    (repo / "новый файл.txt").write_text("changed\n", encoding="utf-8")
    from vanguard.audit_snapshot import is_stale
    assert is_stale(repo, result)


def test_write_prepare_keeps_clean_tree_gate(tmp_path):
    repo = tmp_path / "project"
    repo.mkdir()
    (repo / "tracked.txt").write_text("base\n", encoding="utf-8")
    git(repo, "init", "-b", "main")
    git(repo, "add", "tracked.txt")
    git(repo, "-c", "user.name=test", "-c", "user.email=test@example.com", "commit", "-m", "base")
    (repo / "tracked.txt").write_text("dirty\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Project must be clean"):
        prepare_request(repo, "inspect", tmp_path / "jobs", planner=None)
