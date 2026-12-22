import json

import pytest

from vanguard.conversations import MAX_REQUEST_BYTES
from vanguard.conversations import append_progress, list_conversations, read_conversation


def create_job(jobs_dir, repo, job_id, title, phase, created_at):
    job = jobs_dir / job_id
    job.mkdir(parents=True)
    (job / "request.md").write_text(f"Build {title}\nAcceptance criteria", encoding="utf-8")
    (job / "plan.json").write_text(json.dumps({
        "name": title,
        "spec": "Observable outcome",
        "tasks": [{"id": "slice", "title": "First slice", "depends_on": []}],
        "integration_checks": [],
    }), encoding="utf-8")
    (job / "lifecycle.json").write_text(json.dumps({
        "job_id": job_id,
        "repo": str(repo),
        "phase": phase,
        "created_at": created_at,
        "updated_at": created_at,
        "backend": "codex",
    }), encoding="utf-8")
    return job


def test_list_conversations_is_newest_first_and_repository_scoped(tmp_path):
    repo = tmp_path / "app"
    other_repo = tmp_path / "other-app"
    repo.mkdir()
    other_repo.mkdir()
    jobs = tmp_path / ".vanguard" / "jobs"
    create_job(jobs, repo, "older", "Old feature", "complete", "2026-01-01T00:00:00Z")
    create_job(jobs, repo, "newer", "New feature", "planned", "2026-01-02T00:00:00Z")
    create_job(jobs, other_repo, "foreign", "Other project", "complete", "2026-01-03T00:00:00Z")

    records = list_conversations(jobs, repo)

    assert [record["id"] for record in records] == ["newer", "older"]
    assert records[0]["title"] == "New feature"
    assert records[0]["phase"] == "planned"


def test_read_conversation_restores_plan_progress_and_worker_state(tmp_path):
    repo = tmp_path / "app"
    repo.mkdir()
    job = create_job(tmp_path / ".vanguard" / "jobs", repo, "job-1", "Feature", "paused",
                     "2026-01-01T00:00:00Z")
    append_progress(job, "Worker checkpoint saved")
    state_dir = tmp_path / ".vanguard" / "runs" / "job-1"
    state_dir.mkdir(parents=True)
    (state_dir / "state.json").write_text(json.dumps({"status": "paused", "task": "slice"}), encoding="utf-8")

    chat = read_conversation(job)

    assert chat["request"].startswith("Build Feature")
    assert chat["plan"]["tasks"][0]["title"] == "First slice"
    assert chat["lifecycle"]["phase"] == "paused"
    assert chat["progress"] == "Worker checkpoint saved\n"
    assert chat["run_state"]["task"] == "slice"


def test_conversation_progress_view_is_bounded_and_append_only(tmp_path):
    repo = tmp_path / "app"
    repo.mkdir()
    job = create_job(tmp_path / ".vanguard" / "jobs", repo, "job-2", "Feature", "running",
                     "2026-01-01T00:00:00Z")
    for index in range(4):
        append_progress(job, f"event {index}")

    chat = read_conversation(job, progress_limit=2)

    assert chat["progress"] == "event 2\nevent 3\n"
    assert (job / "progress.log").read_text(encoding="utf-8") == (
        "event 0\nevent 1\nevent 2\nevent 3\n"
    )


def test_metadata_list_skips_request_body_and_selected_read_is_bounded(tmp_path):
    repo = tmp_path / "app"
    repo.mkdir()
    job = create_job(tmp_path / ".vanguard" / "jobs", repo, "0123456789ab", "Feature", "paused",
                     "2026-01-01T00:00:00Z")
    (job / "request.md").write_text("x" * (MAX_REQUEST_BYTES + 1), encoding="utf-8")

    rows = list_conversations(job.parent, repo, metadata_only=True)
    assert len(rows) == 1
    assert rows[0]["title"] == "Feature"
    with pytest.raises(ValueError, match="byte limit"):
        read_conversation(job, include_progress=False)
