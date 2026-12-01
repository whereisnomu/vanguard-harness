import threading
import time

import pytest

from vanguard.coordination import CoordinationConflict, FileLock, ProjectCoordinator


def test_deadline_bounds_wait_for_delayed_lease_owner(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    owner = ProjectCoordinator(tmp_path / ".vanguard", repo, lease_seconds=5, poll_seconds=0.02)
    waiter = ProjectCoordinator(tmp_path / ".vanguard", repo, lease_seconds=5, poll_seconds=0.02)
    foreign = owner.acquire("owner", tmp_path / "owner", ["src/"])
    deadline = time.monotonic() + 0.12

    started = time.monotonic()
    with pytest.raises(CoordinationConflict):
        waiter.acquire("waiter", tmp_path / "waiter", ["src/app.py"],
                       wait_seconds=2, deadline=deadline)

    assert time.monotonic() - started < 0.5
    assert {claim["run_id"] for claim in owner.active_claims()} == {"owner"}
    assert foreign.release() is True


def test_registry_os_lock_itself_is_within_deadline(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    waiter = ProjectCoordinator(tmp_path / ".vanguard", repo, poll_seconds=2)
    held = threading.Event()
    release = threading.Event()

    def hold():
        with FileLock(waiter.lock_path):
            held.set()
            release.wait(1)

    thread = threading.Thread(target=hold)
    thread.start()
    try:
        assert held.wait(1)
        started = time.monotonic()
        with pytest.raises(CoordinationConflict, match="deadline"):
            waiter.acquire("waiter", tmp_path / "waiter", ["src/"], wait_seconds=2,
                           deadline=started + 0.15)
        assert time.monotonic() - started < 0.6
    finally:
        release.set()
        thread.join(timeout=2)
    assert waiter.active_claims() == []
