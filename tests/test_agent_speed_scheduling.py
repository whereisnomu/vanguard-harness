import threading

import pytest
from test_runner import contract, task, worker
from test_runner import repo as repo

from vanguard.runner import Orchestrator


@pytest.mark.parametrize("constraint", ["resource", "limit", "prefix"])
def test_serialized_worker_receives_integrated_tip(repo, tmp_path, constraint):
    first, second = task("one"), task("two")
    data = contract([first, second])
    if constraint == "resource":
        first["exclusive_resources"] = second["exclusive_resources"] = ["database"]
    elif constraint == "limit":
        data["max_workers"] = 1
    else:
        first["paths"].append("shared/")
        second["paths"].append("shared/nested/file")

    def serial(item, directory, context):
        if item["id"] == "two":
            assert (directory / "one.txt").is_file()
        return worker(item, directory, context)

    result = Orchestrator(repo, data, tmp_path / "run", serial, max_workers=2).execute()
    assert result["tasks"]["two"]["status"] == "merged", result["tasks"]["two"]


def test_parallel_failure_blocks_dependent_until_retry(repo, tmp_path):
    data = contract([task("one"), task("two"), task("three", ["one"])])
    barrier = threading.Barrier(2)

    def parallel(item, directory, context):
        barrier.wait(timeout=60)
        if item["id"] == "one":
            raise ValueError("fixture failure")
        return worker(item, directory, context)

    root = tmp_path / "run"
    result = Orchestrator(repo, data, root, parallel, max_workers=2).execute()
    assert [result["tasks"][key]["status"] for key in ("one", "two", "three")] == [
        "failed", "merged", "blocked"]
    result = Orchestrator(repo, data, root, worker, max_workers=2, resume=True, retry_failed=True).execute()
    assert result["status"] == "complete"
    assert result["tasks"]["two"]["attempt"] == 1
