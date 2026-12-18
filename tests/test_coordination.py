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


def test_expired_claim_is_reclaimed_and_foreign_release_is_ignored(tmp_path):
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
    replacement = other.acquire("run-b", tmp_path / "run-b", ["src/"])
    assert replacement.record["run_id"] == "run-b"
    replacement.release()
    assert lease.release() is False


def test_claim_from_a_dead_local_process_is_pruned_immediately(tmp_path):
    import os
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
             "paths": ["src/"], "owner": f"{socket.gethostname()}:{os.getpid()}:dead-owner",
             "pid": dead.pid, "heartbeat_at": "2026-01-01T00:00:00+00:00",
             "lease_until": time.time() + 300, "status": "active"}
    storage.save_json(owner.registry_path, {"version": coordination.COORDINATION_VERSION,
                                            "repo": str(owner.repo), "claims": [claim]})

    # A read-only view reports the stored claim; the writing path prunes it.
    assert [row["run_id"] for row in owner.active_claims(refresh=False)] == ["run-dead"]
    assert owner.active_claims() == []
    assert [row["run_id"] for row in owner.active_claims(refresh=False)] == []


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
