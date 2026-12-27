import json

from vanguard.cli import main
from vanguard.artifacts import ArtifactCollector
from vanguard.evaluation import Evaluation
from vanguard.outcomes import OutcomeStore
from vanguard.cli import outcome_summary, scorecard_summary


def test_legacy_merged_run_has_unknown_outcome_and_scorecard_json(tmp_path, capsys):
    run = tmp_path / "run"
    run.mkdir()
    (run / "state.json").write_text(json.dumps({
        "run_id": "a1b2c3d4e5f6", "status": "complete",
        "tasks": {"build": {"status": "merged", "attempt": 1}},
    }), encoding="utf-8")

    assert main(["outcomes", str(run), "--json"]) == 0
    outcomes = json.loads(capsys.readouterr().out)
    assert outcomes["version"] == 1
    assert outcomes["tasks"]["build"]["execution_status"] == "merged"
    assert outcomes["tasks"]["build"]["status"] == "unknown"
    assert outcomes["tasks"]["build"]["uncertainty"]

    assert main(["scorecard", str(run), "--json"]) == 0
    scorecard = json.loads(capsys.readouterr().out)
    assert scorecard["version"] == 1
    assert scorecard["attempted"] == 1
    assert scorecard["usage"]["cost_usd"] is None


def _strict_run(root, attempt=1, verdict="pass"):
    root.mkdir(exist_ok=True)
    run_id = "a1b2c3d4e5f6"
    (root / "state.json").write_text(json.dumps({"run_id": run_id, "status": "complete",
        "tasks": {"build": {"status": "merged", "attempt": attempt}}}), encoding="utf-8")
    (root / "plan.json").write_text(json.dumps({"plan_contract": "outcomes-v1", "tasks": [
        {"id": "build", "outcomes": [{"id": "saved", "required": True}]},
    ]}), encoding="utf-8")
    revision = {"head": "a" * 40, "index_sha256": "b" * 40, "files_sha256": "c" * 40}
    evaluation = Evaluation(root, run_id)
    evaluation.append(("build", 1), kind="candidate", source="controller", phase="commit",
                      status="completed", revision=revision)
    artifact = ArtifactCollector(root).collect(b"checked", name="proof.json", media_type="application/json",
                                                collector="controller-check")
    OutcomeStore(root, run_id).record(task_id="build", attempt=1, criterion_id="saved", revision=revision,
        verdict=verdict, observer="controller", expected="saved", observed="saved", artifacts=[artifact])
    doc_path = root / "evaluation/build/1/outcomes.json"
    document = json.loads(doc_path.read_text(encoding="utf-8"))
    document["outcomes"][0]["artifacts"][0]["revision"] = revision
    doc_path.write_text(json.dumps(document), encoding="utf-8")
    return root


def test_current_controller_pass_requires_matching_candidate_and_revalidated_artifact(tmp_path):
    root = _strict_run(tmp_path / "run")
    assert outcome_summary(root)["tasks"]["build"]["status"] == "pass"
    (root / "artifacts/proof.json").write_bytes(b"mutated")
    result = outcome_summary(root)["tasks"]["build"]
    assert result["status"] == "unknown"


def test_old_attempt_cannot_pass_current_task(tmp_path):
    root = _strict_run(tmp_path / "run", attempt=2)
    assert outcome_summary(root)["tasks"]["build"]["status"] == "unknown"


def test_stale_candidate_revision_is_unknown_and_verified_failure_remains_fail(tmp_path):
    root = _strict_run(tmp_path / "stale")
    manifest = root / "evaluation/build/1.json"
    document = json.loads(manifest.read_text(encoding="utf-8"))
    document["events"][0]["revision"] = {"head": "d" * 40, "index_sha256": "e" * 40,
                                         "files_sha256": "f" * 40}
    manifest.write_text(json.dumps(document), encoding="utf-8")
    assert outcome_summary(root)["tasks"]["build"]["status"] == "unknown"
    failed = _strict_run(tmp_path / "failed", verdict="fail")
    assert outcome_summary(failed)["tasks"]["build"]["status"] == "fail"


def test_evaluation_manifest_symlink_is_not_read_for_outcomes_or_scorecard(tmp_path, monkeypatch):
    import vanguard.evaluation as evaluation_module

    root = _strict_run(tmp_path / "run")
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps({"events": [{"secret": "outside"}]}), encoding="utf-8")
    manifest = root / "evaluation/build/1.json"
    manifest.unlink()
    try:
        manifest.symlink_to(outside)
    except (OSError, NotImplementedError):
        return
    opened = []
    original = evaluation_module.json.loads
    def observe(data, *args, **kwargs):
        opened.append(str(data))
        return original(data, *args, **kwargs)
    monkeypatch.setattr(evaluation_module.json, "loads", observe)
    assert outcome_summary(root)["tasks"]["build"]["status"] == "unknown"
    scorecard_summary(root)
    assert not any("outside" in value for value in opened)



def test_scorecard_aggregates_each_bounded_attempt_once(tmp_path):
    root = _strict_run(tmp_path / "run", attempt=2)
    evaluation = Evaluation(root, "a1b2c3d4e5f6")
    evaluation.append(("build", 1), kind="worker", phase="worker", seconds=3)
    evaluation.append(("build", 2), kind="worker", phase="worker", seconds=7)
    result = scorecard_summary(root)
    assert result["attempted"] == 2
    assert result["retries"] == 1
    assert result["phase_seconds"]["worker"] == 10
