"""Resolve a saved job's status from its most authoritative local artifacts."""

from pathlib import Path

from .process import process_alive
from .storage import read_json


def job_status(job_dir, run_dir, lifecycle=None):
    job_dir, run_dir = Path(job_dir), Path(run_dir)
    lifecycle = lifecycle if lifecycle is not None else read_json(job_dir / "lifecycle.json", {})
    state = read_json(run_dir / "state.json", {})
    coordination = read_json(run_dir / "coordination.json", None)
    status = state.get("status", lifecycle.get("phase", "unknown"))
    if not state and coordination and coordination.get("status") in ("waiting", "blocked"):
        status = coordination["status"]
    if status == "running":
        worker = read_json(job_dir / "worker.json", {})
        if not process_alive(worker.get("pid"), worker.get("creation_time")):
            status = "interrupted"
    return status, state, coordination
