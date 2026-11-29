import json

from vanguard.cli import main, parser


def test_worker_run_uses_persisted_profile_and_cli_runner(tmp_path, monkeypatch, capsys):
    import vanguard.launcher as launcher

    config = tmp_path / "harness.toml"
    config.write_text("", encoding="utf-8")
    job = tmp_path / ".vanguard" / "jobs" / "a1b2c3d4e5f6"
    job.mkdir(parents=True)
    (job / "lifecycle.json").write_text(json.dumps({"backend": "codex", "model": "gpt-test"}),
                                        encoding="utf-8")
    observed = {}

    def execute(job_dir, profile, model, config_file=None, runner=None):
        observed.update(job_dir=job_dir, profile=profile, model=model, config_file=config_file,
                        runner=runner)
        return {"status": "complete", "run_dir": tmp_path / "run", "integration_path": None,
                "exit_code": 0}

    monkeypatch.setattr(launcher, "execute_prepared_plan", execute)

    assert main(["--config", str(config), "worker-run", str(job)]) == 0
    capsys.readouterr()
    assert observed["profile"] == "codex"
    assert observed["model"] == "gpt-test"
    assert observed["config_file"] == config.resolve()
    assert observed["runner"] is main


def test_cli_lists_simple_client_connection_commands():
    cli = parser()
    help_text = cli.format_help()
    assert "connect" in help_text
    connect = cli._subparsers._group_actions[0].choices["connect"]
    connect_help = connect.format_help()
    assert "codex" in connect_help and "opencode" in connect_help


def test_cli_status_reports_waiting_run_before_state_exists(tmp_path, capsys):
    run = tmp_path / "run"
    run.mkdir()
    (run / "coordination.json").write_text(json.dumps({"status": "waiting", "run_id": "run-1"}),
                                            encoding="utf-8")

    assert main(["status", str(run)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "waiting"
    assert result["coordination"]["run_id"] == "run-1"
