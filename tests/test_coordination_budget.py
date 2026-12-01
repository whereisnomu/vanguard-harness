import time

import pytest

from vanguard.coordination import CoordinationConflict, ProjectCoordinator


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
