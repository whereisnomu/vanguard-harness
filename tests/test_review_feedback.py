import json

import pytest

from vanguard.dispatch_evidence import DispatchJournal, TaskDispatch
from vanguard.memory import Memory
from vanguard.review_feedback import preview_feedback, promote_feedback
from vanguard.step_review import add_review


def fixture(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    run = tmp_path / "run"
    run.mkdir()
    state = {"run_id": "run-1", "repo": str(repo),
             "tasks": {"task": {"attempt": 1, "envelope_sha256": "abc"}}}
    (run / "state.json").write_text(json.dumps(state), encoding="utf-8")
    journal = DispatchJournal(run, state)
    dispatch = TaskDispatch(journal, {"run_id": "run-1", "task_id": "task", "policy_version": 1,
                            "allowed_tools": [], "risk_tier": "low", "data_class": "public",
                            "budgets": {"max_cost": None}}, "abc", 1, False)
    step = dispatch.begin("model")
    dispatch.finish(step, "returned")
    review = add_review(run, step, "Check input validation", "reviewer")
    return repo, run, review["id"]


def test_promotion_requires_matching_preview_and_stays_project_local(tmp_path):
    repo, run, review = fixture(tmp_path)
    preview = preview_feedback(repo, run, review)
    memory = tmp_path / "memory.sqlite3"
    with pytest.raises(ValueError, match="digest"):
        promote_feedback(repo, run, review, "bad", memory)
    assert not memory.exists()
    promote_feedback(repo, run, review, preview["sha256"], memory)
    facts = Memory(memory, readonly=True).search(str(repo.resolve()))
    assert facts[0]["kind"] == "review-feedback"
    assert "Check input validation" in facts[0]["content"]
    assert Memory(memory, readonly=True).search(str(tmp_path / "other")) == []


def test_wrong_project_and_changed_review_are_rejected(tmp_path):
    repo, run, review = fixture(tmp_path)
    preview = preview_feedback(repo, run, review)
    with pytest.raises(ValueError, match="project"):
        preview_feedback(tmp_path, run, review)
    path = run / "step-reviews" / (review + ".json")
    record = json.loads(path.read_text(encoding="utf-8"))
    record["comment"] = "Changed"
    path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ValueError, match="digest"):
        promote_feedback(repo, run, review, preview["sha256"], tmp_path / "memory.sqlite3")
