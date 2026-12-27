import json

from vanguard.cli import main


def test_release_status_keeps_independent_live_gates_visible(tmp_path, capsys):
    run = tmp_path / "run"
    run.mkdir()
    (run / "state.json").write_text(json.dumps({
        "version": 1,
        "run_id": "a1b2c3d4e5f6",
        "status": "complete",
        "tasks": {"build": {"status": "merged", "attempt": 1,
                              "worker": {"backend": "hermes", "provider": "local",
                                         "model": "test-model"}}},
    }), encoding="utf-8")

    assert main(["release-status", str(run)]) == 0
    result = json.loads(capsys.readouterr().out)

    assert result["profile"]["backend"] == "hermes"
    assert result["profile"]["model"] == "test-model"
    capabilities = result["capabilities"]["saved-worker-metadata"]["capabilities"]
    assert capabilities["files"]["status"] == "available"
    assert result["outcomes"]["tasks"]["build"]["status"] == "unknown"
    assert result["scorecard"]["usage"]["coverage"] == "unknown"
    assert result["live_gates"]["ui"]["status"] in {"blocked", "not_run"}
    assert result["live_gates"]["vscode_native_ui"]["status"] in {"blocked", "not_run"}
