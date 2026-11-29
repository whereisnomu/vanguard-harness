import json

from vanguard.cli import main
from vanguard.process import git


def test_evidence_command_returns_metadata_without_worker_payload(tmp_path, capsys):
    run = tmp_path / "run"
    (run / "evaluation" / "one").mkdir(parents=True)
    (run / "state.json").write_text(json.dumps({
        "run_id": "run-1", "status": "failed", "repo": str(tmp_path),
        "integration_path": str(run / "integration"),
    }), encoding="utf-8")
    (run / "evaluation" / "one" / "1.json").write_text(json.dumps({
        "schema_version": 1, "run_id": "run-1", "task_id": "one", "attempt": 1,
        "provenance": "unverified", "events": [{
            "phase": "worker", "status": "completed", "payload": "do-not-print",
        }],
    }), encoding="utf-8")

    assert main(["evidence", str(run)]) == 0
    output = capsys.readouterr().out
    result = json.loads(output)
    assert result["raw_payloads"] is False
    assert result["manifests"][0]["events"] == 1
    assert "do-not-print" not in output


def test_evidence_replay_only_runs_built_in_read_only_git_check(tmp_path, capsys):
    run = tmp_path / "run"
    integration = run / "integration"
    integration.mkdir(parents=True)
    git(integration, "init", "-b", "main")
    (integration / "README.md").write_text("clean\n", encoding="utf-8")
    git(integration, "add", ".")
    git(integration, "-c", "user.name=Test", "-c", "user.email=test@localhost", "commit", "-m", "initial")
    (run / "state.json").write_text(json.dumps({
        "run_id": "run-2", "status": "complete", "repo": str(tmp_path),
        "integration_path": str(integration),
    }), encoding="utf-8")

    assert main(["evidence-replay", str(run), "git-diff-check"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["mutated"] is False
    assert result["acceptance"] == "not-authorized"
    assert result["result"]["code"] == 0
