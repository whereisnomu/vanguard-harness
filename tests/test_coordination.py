import json
import threading
import time

import pytest

from vanguard.coordination import CoordinationConflict, ProjectCoordinator


def coordinator(tmp_path, repo):
    return ProjectCoordinator(tmp_path / ".vanguard", repo, lease_seconds=5, poll_seconds=1)


def test_disjoint_projects_paths_can_run_in_parallel(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    first = coordinator(tmp_path, repo)
    second = coordinator(tmp_path, repo)
    lease_a = first.acquire("run-a", tmp_path / "run-a", ["src/"])
    lease_b = second.acquire("run-b", tmp_path / "run-b", ["docs/"])
    assert {row["run_id"] for row in first.active_claims()} == {"run-a", "run-b"}
    lease_a.release()
    lease_b.release()
    assert first.active_claims() == []


def test_overlapping_paths_are_rejected_without_waiting(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    first = coordinator(tmp_path, repo)
    second = coordinator(tmp_path, repo)
    lease = first.acquire("run-a", tmp_path / "run-a", ["src/"])
    with pytest.raises(CoordinationConflict) as error:
        second.acquire("run-b", tmp_path / "run-b", ["src/app.py"], wait_seconds=0)
    assert error.value.conflicts[0]["run_id"] == "run-a"
    lease.release()


def test_overlapping_paths_queue_until_the_owner_releases(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    first = coordinator(tmp_path, repo)
    second = coordinator(tmp_path, repo)
    owner = first.acquire("run-a", tmp_path / "run-a", ["src/"])
    acquired = []

    def wait_for_owner():
        lease = second.acquire("run-b", tmp_path / "run-b", ["src/app.py"], wait_seconds=3)
        acquired.append(lease)

    thread = threading.Thread(target=wait_for_owner)
    thread.start()
    time.sleep(0.4)
    owner.release()
    thread.join(timeout=4)
    assert not thread.is_alive()
    assert len(acquired) == 1
    acquired[0].release()


def test_path_prefixes_do_not_overblock_sibling_directories(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    owner = coordinator(tmp_path, repo)
    other = coordinator(tmp_path, repo)
    lease = owner.acquire("run-a", tmp_path / "run-a", ["src2/"])
    available = other.acquire("run-b", tmp_path / "run-b", ["src/"])
    available.release()
    lease.release()


def test_expired_live_claim_is_not_reclaimed_and_foreign_release_is_ignored(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    owner = coordinator(tmp_path, repo)
    other = coordinator(tmp_path, repo)
    lease = owner.acquire("run-a", tmp_path / "run-a", ["src/"])
    registry = owner.registry_path
    value = json.loads(registry.read_text(encoding="utf-8"))
    value["claims"][0]["lease_until"] = time.time() - 1
    registry.write_text(json.dumps(value), encoding="utf-8")
    assert other.release("run-a", "not-the-owner") is False
    with pytest.raises(CoordinationConflict):
        other.acquire("run-b", tmp_path / "run-b", ["src/"])
    assert lease.release() is True


def test_claim_from_a_dead_local_process_requires_explicit_recovery(tmp_path):
    # The stored claim below uses the legacy repo path spelling; identity for a
    # non-Git directory equals that resolved path.
    import socket
    import subprocess
    import sys

    from vanguard import coordination, storage

    repo = tmp_path / "repo"
    repo.mkdir()
    owner = coordinator(tmp_path, repo)
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait(timeout=30)
    claim = {"version": coordination.COORDINATION_VERSION, "run_id": "run-dead",
             "run_dir": str(tmp_path / "run-dead"), "repo": str(owner.repo),
             "paths": ["src/"], "owner": f"{socket.gethostname()}:{dead.pid}:dead-owner",
             "pid": dead.pid, "heartbeat_at": "2026-01-01T00:00:00+00:00",
             "lease_until": time.time() + 300, "status": "active"}
    storage.save_json(owner.registry_path, {"version": coordination.COORDINATION_VERSION,
                                            "repo": str(owner.repo), "claims": [claim]})

    # Inspection and ordinary writes preserve the claim until explicit recovery.
    assert [row["run_id"] for row in owner.active_claims(refresh=False)] == ["run-dead"]
    assert [row["run_id"] for row in owner.active_claims()] == ["run-dead"]
    diagnostic = owner.registry_diagnostic()
    owner.recover_registry(diagnostic["sha256"], approve=True)
    assert [row["run_id"] for row in owner.active_claims(refresh=False)] == []


def _git(cwd, *args):
    import subprocess

    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def test_non_git_directory_inside_repository_does_not_claim_parent_project(tmp_path):
    from vanguard.coordination import project_metadata_dir, repo_identity

    parent = tmp_path / "parent"
    parent.mkdir()
    _git(parent, "init")
    nested = parent / "temporary" / "repo"
    nested.mkdir(parents=True)

    assert repo_identity(nested) == str(nested.resolve())
    assert project_metadata_dir(nested) is None


def test_foreign_registry_blocks_view_without_rewriting(tmp_path):
    from vanguard.coordination import CoordinationError
    from vanguard.project_view import project_view

    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    owner = coordinator(tmp_path, repo)
    owner.registry_path.parent.mkdir(parents=True)
    content = json.dumps({"version": 1, "repo": "foreign-project", "claims": []})
    owner.registry_path.write_text(content, encoding="utf-8")

    with pytest.raises(CoordinationError, match="project identity"):
        project_view(repo)
    assert owner.registry_path.read_text(encoding="utf-8") == content


def test_blocked_path_can_use_independently_available_path(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    first = coordinator(tmp_path, repo)
    second = coordinator(tmp_path, repo)
    lease = first.acquire("owner", tmp_path / "owner", ["src/"])
    try:
        with pytest.raises(CoordinationConflict):
            second.acquire("blocked", tmp_path / "blocked", ["src/app.py"])
        alternative = second.acquire("alternative", tmp_path / "alternative", ["docs/"])
        try:
            assert {claim["run_id"] for claim in first.active_claims(refresh=False)} == {
                "owner", "alternative"
            }
        finally:
            alternative.release()
    finally:
        lease.release()


def test_linked_worktrees_share_claims_and_separate_clones_stay_isolated(tmp_path):
    main = tmp_path / "main"
    main.mkdir()
    _git(main, "init", "-b", "main")
    (main / "README.md").write_text("root", encoding="utf-8")
    _git(main, "add", ".")
    _git(main, "commit", "-m", "init")
    linked = tmp_path / "linked"
    _git(main, "worktree", "add", "-b", "feature", str(linked))
    clone = tmp_path / "clone"
    _git(tmp_path, "clone", str(main), str(clone))

    first = coordinator(tmp_path, main)
    second = coordinator(tmp_path, linked)
    other_clone = coordinator(tmp_path, clone)
    assert first.identity == second.identity
    assert first.identity != other_clone.identity

    lease = first.acquire("run-a", tmp_path / "run-a", ["src/"])
    assert [row["run_id"] for row in second.active_claims()] == ["run-a"]
    with pytest.raises(CoordinationConflict):
        second.acquire("run-b", tmp_path / "run-b", ["src/app.py"], wait_seconds=0)
    disjoint = second.acquire("run-c", tmp_path / "run-c", ["docs/"], wait_seconds=0)
    isolated = other_clone.acquire("run-d", tmp_path / "run-d", ["src/"], wait_seconds=0)
    assert [row["run_id"] for row in second.active_claims()] == ["run-a", "run-c"]
    assert [row["run_id"] for row in other_clone.active_claims()] == ["run-d"]
    isolated.release()
    disjoint.release()
    lease.release()
    assert first.active_claims() == []


def test_heartbeat_extends_live_claim_and_owner_can_release(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    owner = coordinator(tmp_path, repo)
    lease = owner.acquire("run-a", tmp_path / "run-a", ["src/"])
    old_expiry = lease.record["lease_until"]
    lease.start_heartbeat()
    time.sleep(1.8)
    assert lease.record["lease_until"] >= old_expiry
    assert lease.release() is True


def test_equivalent_literal_paths_cannot_bypass_a_claim(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    owner = coordinator(tmp_path, repo)
    other = coordinator(tmp_path, repo)
    lease = owner.acquire("run-a", tmp_path / "a", ["src/app.py"])
    try:
        with pytest.raises(CoordinationConflict):
            other.acquire("run-b", tmp_path / "b", ["src/./app.py"])
    finally:
        lease.release()
