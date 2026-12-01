import hashlib

import pytest

from vanguard.outcomes import OutcomeStore


REVISION = {"head": "a" * 40, "index_sha256": "b" * 64, "files_sha256": "c" * 64}


def test_missing_outcomes_are_unknown_and_verdicts_remain_distinct(tmp_path):
    store = OutcomeStore(tmp_path, "run-1")
    assert store.read("task-one", 1)["outcomes"] == []
    for verdict in ("fail", "unknown", "blocked"):
        store.record(task_id="task-one", attempt=1, criterion_id="saved", revision=REVISION,
                     verdict=verdict, observer="controller", expected="x", observed="y",
                     artifacts=[])
    assert [item["verdict"] for item in store.read("task-one", 1)["outcomes"]] == [
        "fail", "unknown", "blocked"]


def test_worker_observation_cannot_promote_controller_verdict(tmp_path):
    store = OutcomeStore(tmp_path, "run-1")
    store.record(task_id="task-one", attempt=1, criterion_id="saved", revision=REVISION,
                 verdict="pass", observer="worker", expected="yes", observed="yes", artifacts=[])
    outcome = store.read("task-one", 1)["outcomes"][0]
    assert outcome["verdict"] == "unknown"
    assert outcome["observer"] == "worker"


def test_controller_pass_validates_artifact_and_exact_identity(tmp_path):
    store = OutcomeStore(tmp_path, "run-1")
    artifact = tmp_path / "artifacts" / "proof.txt"
    artifact.parent.mkdir()
    artifact.write_text("verified", encoding="utf-8")
    pointer = {"path": "artifacts/proof.txt", "media_type": "text/plain",
               "sha256": hashlib.sha256(b"verified").hexdigest(), "size": 8,
               "collector": "controller"}
    values = {"task_id": "task-one", "attempt": 1, "criterion_id": "saved",
              "revision": REVISION, "verdict": "pass", "observer": "controller",
              "expected": "saved", "observed": "saved", "artifacts": [pointer]}
    store.record(**values)
    assert store.read("task-one", 1)["outcomes"][0]["verdict"] == "pass"
    pointer["path"] = "../outside.txt"
    with pytest.raises(ValueError):
        store.record(**values)
    with pytest.raises(ValueError):
        store.record(**{**values, "attempt": 0})
