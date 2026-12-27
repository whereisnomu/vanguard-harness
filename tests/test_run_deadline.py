import json

from test_runner import contract, repo as repo, task

from vanguard.coordination import ProjectCoordinator
from vanguard.runner import Orchestrator


def test_lease_deadline_persists_admission_checkpoint_and_blocks_resume(repo, tmp_path):
    root = tmp_path / "vanguard"
    coordinator = ProjectCoordinator(root, repo, lease_seconds=20)
    lease = coordinator.acquire("foreign-run", root / "runs" / "foreign", ["one.txt"])
    directory = root / "runs" / "waiter"
    plan = contract([task("one")])
    plan["control_plane"] = {"run_budget_seconds": 1, "cancellation_grace_seconds": 1}
    calls = []

    def worker(*args):
        calls.append(args)

    def controller(**kwargs):
        return Orchestrator(repo, plan, directory, worker, coordination_wait_seconds=5, **kwargs)

    try:
        first = controller().execute()
        assert first["status"] == "paused"
        assert first["integration_initialized"] is False
        assert first["run_budget"]["blocker"] == "Run deadline expired"
        assert json.loads((directory / "state.json").read_text())["status"] == "paused"
        again = controller(resume=True).execute()
        assert again["status"] == "paused"
        assert again["run_budget"]["expires_at"] == first["run_budget"]["expires_at"]
        assert again["run_budget"]["remaining_seconds"] <= first["run_budget"]["remaining_seconds"]
        assert [row["owner"] for row in coordinator.active_claims()] == [lease.owner]
        assert calls == []
    finally:
        lease.release()
