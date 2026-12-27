"""Observable attempt outcomes from disposable repositories and synthetic workers."""
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest

from test_runner import contract, repo as runner_repo, task, worker
from vanguard.learning_episodes import EpisodeConflict, EpisodeStore
from vanguard.runner import Orchestrator

repo = runner_repo


def rows(path):
    with closing(sqlite3.connect(path)) as db:
        return [json.loads(row[0]) for row in db.execute("SELECT payload FROM episodes")]


def test_controller_records_rejection_and_distinct_verified_retry(repo, tmp_path):
    run = tmp_path / "runtime" / "runs" / "example"
    plan = contract([task("one")])

    def spoof(t, directory, context):
        t["checks"].clear()
        return {"verified": True, "outcome": "accepted", "backend": "fixture",
                "total_tokens": 0, "summary": "private worker text"}

    options = {"runtime": {"selected": {"profile": "private route", "backend": "example",
                                       "model_version": "configured, not observed"}}}
    failed = Orchestrator(repo, plan, run, worker=spoof, **options).execute()
    assert failed["tasks"]["one"]["status"] == "failed"
    accepted = Orchestrator(repo, plan, run, worker=worker, resume=True, retry_failed=True,
                            **options).execute()
    assert accepted["status"] == "complete"

    paths = list((tmp_path / "runtime" / "learning").glob("*/episodes.sqlite3"))
    assert len(paths) == 1
    episodes = rows(paths[0])
    rejected, verified = sorted(episodes, key=lambda row: row["attempt"])
    assert rejected["episode_id"] != verified["episode_id"]
    assert (rejected["verification"], rejected["outcome"]) == ("unverified", "rejected")
    assert (verified["verification"], verified["outcome"]) == ("verified", "accepted")
    assert rejected["metrics"]["retry_count"] == 0
    assert verified["metrics"]["retry_count"] == 1
    assert rejected["metrics"]["total_tokens"] is None
    assert rejected["served_model_version_sha256"] is None
    assert rejected["evidence_class"] == "unknown"
    assert rejected["route_sha256"] == verified["route_sha256"]
    assert rejected["checks"] == {"passed": 0, "failed": 1}
    assert verified["checks"] == {"passed": 2, "failed": 0}
    assert "private" not in json.dumps(episodes)


def test_required_human_gate_is_recorded_as_unknown(repo, tmp_path, monkeypatch):
    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "1")
    run = tmp_path / "runtime" / "runs" / "example"
    plan = contract([task("one")])
    plan["risk_review"] = {"risk": "high", "human_gate_required": True}

    runtime = {"selected": {"profile": "codex", "backend": "codex", "model": "gpt-test"}}
    state = Orchestrator(repo, plan, run, worker=worker, runtime=runtime).execute()
    assert state["tasks"]["one"]["status"] == "failed"
    assert "review_required" in state["tasks"]["one"]["error"]
    assert state["integration_head"] == state["base"]
    episode, = rows(EpisodeStore(tmp_path / "runtime" / "learning", repo).path)
    assert (episode["verification"], episode["outcome"]) == ("unverified", "unknown")
    assert episode["evidence_class"] == "unknown"


def test_integration_failure_rejects_an_attempt_with_passing_worker_checks(repo, tmp_path):
    runtime = tmp_path / "runtime"
    checks = [["{python}", "-c", "from pathlib import Path; assert Path.cwd().name != 'integration'"]]
    plan = contract([task("one", checks=checks)])
    result = Orchestrator(repo, plan, runtime / "runs" / "example", worker=worker).execute()

    assert result["tasks"]["one"]["status"] == "failed"
    assert result["integration_head"] == result["base"]
    episode, = rows(EpisodeStore(runtime / "learning", repo).path)
    assert episode["checks"] == {"passed": 1, "failed": 1}
    assert (episode["verification"], episode["outcome"]) == ("unverified", "rejected")


def test_controller_dispatch_usage_preserves_observed_zero(repo, tmp_path, monkeypatch):
    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "1")
    runtime = tmp_path / "runtime"

    def fixture_worker(t, directory, context):
        context["dispatch_policy"].invoke(
            "model", lambda: (None, {"total_tokens": 0, "cost_usd": 0}),
            billable=True, model_usage=True,
        )
        return worker(t, directory, context)

    result = Orchestrator(repo, contract([task("one")]), runtime / "runs" / "example",
                          worker=fixture_worker, evidence_class="fixture").execute()
    assert result["status"] == "complete"
    episode, = rows(EpisodeStore(runtime / "learning", repo).path)
    assert episode["metrics"]["total_tokens"] == 0
    assert episode["metrics"]["cost_usd"] == 0


def test_real_route_is_labeled_only_after_worker_invocation(repo, tmp_path):
    run = tmp_path / "runtime" / "runs" / "example"
    plan = contract([task("one")])
    runtime = {"selected": {"profile": "codex", "backend": "codex", "model": "gpt-test"}}
    result = Orchestrator(repo, plan, run, worker=worker, runtime=runtime).execute()

    assert result["status"] == "complete"
    episode, = rows(EpisodeStore(tmp_path / "runtime" / "learning", repo).path)
    assert episode["evidence_class"] == "live-route"
    assert episode["served_model_version_sha256"] is None


def test_context_rollover_count_is_observed(repo, tmp_path):
    run = tmp_path / "runtime" / "runs" / "example"
    plan = contract([task("one")])
    runner = Orchestrator(repo, plan, run, worker=worker, evidence_class="fixture")

    def rollover(t, directory, context):
        runner.event("context_rollover", task=t["id"], session=2)
        return worker(t, directory, context)

    runner.worker = rollover
    assert runner.execute()["status"] == "complete"
    episode, = rows(EpisodeStore(tmp_path / "runtime" / "learning", repo).path)
    assert episode["metrics"]["context_switch_count"] == 1


@pytest.mark.parametrize("committed", [False, True])
def test_resume_replays_interrupted_episode_write(repo, tmp_path, monkeypatch, committed):
    runtime = tmp_path / "runtime"
    run = runtime / "runs" / "example"
    plan = contract([task("one")])
    runner = Orchestrator(repo, plan, run, worker=worker, evidence_class="fixture")
    store = EpisodeStore(runtime / "learning", repo)

    def interrupted(facts):
        if committed:
            store.record(facts)
        raise OSError("simulated interruption")

    monkeypatch.setattr(runner.episodes, "record", interrupted)
    with pytest.raises(OSError, match="simulated interruption"):
        runner.execute()
    assert store.path.exists() == committed
    before = rows(store.path) if committed else []

    def unexpected_worker(*args):
        pytest.fail("A merged attempt should never rerun to recover its episode")

    result = Orchestrator(repo, plan, run, worker=unexpected_worker, resume=True).execute()
    assert result["status"] == "complete"
    episode, = rows(store.path)
    assert episode["evidence_class"] == "fixture"
    assert episode["attempt"] == 1
    if committed:
        assert [episode] == before


@pytest.fixture
def facts():
    return {
        "run_id": "0123456789ab", "task_id": "example", "attempt": 1,
        "category": "unclassified", "strategy": "implementer",
        "route_sha256": None, "strategy_sha256": "a" * 64, "served_model_version_sha256": None,
        "verification": "unverified", "outcome": "unknown", "evidence_class": "unknown",
        "vanguard_revision": "0.9.3", "evidence_ref": None,
        "checks": {"passed": 0, "failed": 0},
        "metrics": {"retry_count": 0, "recovery_count": None, "context_switch_count": None,
                    "duration_seconds": None, "total_tokens": None, "cost_usd": None},
    }


def test_concurrent_replay_is_idempotent_and_changed_replay_conflicts(tmp_path, facts):
    root = tmp_path / "learning"
    project = tmp_path / "one"
    with ThreadPoolExecutor(max_workers=8) as pool:
        ids = list(pool.map(lambda _: EpisodeStore(root, project).record(facts), range(16)))
    assert len(set(ids)) == 1

    store = EpisodeStore(root, project)
    changed = {**facts, "metrics": {**facts["metrics"], "duration_seconds": 0}}
    with pytest.raises(EpisodeConflict):
        store.record(changed)
    episode, = rows(store.path)
    assert episode["metrics"]["duration_seconds"] is None

    with closing(sqlite3.connect(store.path)) as db:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("UPDATE episodes SET payload = '{}' WHERE episode_id = ?", (ids[0],))
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("DELETE FROM episodes WHERE episode_id = ?", (ids[0],))

    other_store = EpisodeStore(root, tmp_path / "two")
    assert other_store.record(changed) != ids[0]
    other, = rows(other_store.path)
    assert other["project_id"] != episode["project_id"]
    assert other["metrics"]["duration_seconds"] == 0


@pytest.mark.parametrize("extra", [
    {"api_key": "do not store"}, {"title": "private task"}, {"prompt": "private input"},
    {"response": "private output"}, {"evidence_ref": "C:/private/evaluation/example/1.json"},
    {"evidence_ref": ".vanguard/runs/../evaluation/example/1.json"},
    {"strategy": "free text"}, {"route_sha256": "secret-like value"},
    {"checks": {"passed": 0, "failed": 0, "note": "private"}},
])
def test_store_rejects_non_metadata_without_creating_a_database(tmp_path, facts, extra):
    store = EpisodeStore(tmp_path / "learning", tmp_path / "project")
    with pytest.raises(ValueError):
        store.record({**facts, **extra})
    assert not store.path.exists()
