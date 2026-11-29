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
