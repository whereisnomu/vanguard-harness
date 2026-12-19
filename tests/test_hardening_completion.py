"""Regression tests for the remaining 0.12 hardening items."""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from test_mcp_server import _saved_job
from vanguard import __version__, cli, storage
from vanguard.contracts import PLAN_SCHEMA
from vanguard.process import process_alive, process_identity


def _plan():
    return {
        "version": 1,
        "name": "Dry run fixture",
        "spec": "Print resolved execution details without starting work.",
        "risk_review": {"risk": "low", "human_gate_required": False},
        "tasks": [{
            "id": "hello", "title": "Create hello", "prompt": "Write hello.txt",
            "paths": ["hello.txt"],
            "checks": [["{python}", "-m", "pytest", "-q"]],
        }],
        "integration_checks": [["{python}", "-m", "pytest", "-q"]],
    }


def test_approved_run_requires_a_cli_token_and_consumes_it(tmp_path, capsys):
    calls = []

    class FakeProcess:
        pid = 4321

    service, job = _saved_job(tmp_path, risk="high", spawn=lambda argv, **kwargs: (
        calls.append(argv) or FakeProcess()))

    blocked = service.run_task(job.name, approved=True)
    assert blocked["status"] == "approval_required"
    assert blocked["approval_error"] == "missing"
    assert calls == []

    assert cli.main(["--config", str(tmp_path / "harness.toml"), "approve", job.name]) == 0
    approved = json.loads(capsys.readouterr().out)
    assert approved["task_id"] == job.name
    assert approved["token"]

    result = service.run_task(job.name, approved=True)
    assert result["status"] == "running"
    assert not (job / "approval.json").exists()

    # A second call needs a fresh human token.
    lifecycle = json.loads((job / "lifecycle.json").read_text(encoding="utf-8"))
    lifecycle["phase"] = "planned"
    (job / "lifecycle.json").write_text(json.dumps(lifecycle), encoding="utf-8")
    assert service.run_task(job.name, approved=True)["status"] == "approval_required"


def test_approve_reports_an_unknown_task_clearly(tmp_path, capsys):
    from vanguard import approvals

    (tmp_path / "harness.toml").write_text("", encoding="utf-8")
    assert cli.main(["--config", str(tmp_path / "harness.toml"), "approve", "000000000000"]) == 1
    assert "Vanguard task not found: 000000000000" in capsys.readouterr().err

    service, job = _saved_job(tmp_path, risk="high")
    record = approvals.issue_for_task(tmp_path, job.name)
    assert record["plan_sha256"] == json.loads(
        (job / "lifecycle.json").read_text(encoding="utf-8"))["plan_sha256"]
    with pytest.raises(ValueError):
        approvals.issue_for_task(tmp_path, job.name, 5)


def test_expired_approval_token_is_rejected(tmp_path):
    service, job = _saved_job(tmp_path, risk="high")
    lifecycle = json.loads((job / "lifecycle.json").read_text(encoding="utf-8"))
    (job / "approval.json").write_text(json.dumps({
        "version": 1, "task_id": job.name, "plan_sha256": lifecycle["plan_sha256"],
        "token": "old", "issued_at": "2020-01-01T00:00:00+00:00",
        "expires_at": "2020-01-01T00:10:00+00:00",
    }), encoding="utf-8")

    result = service.run_task(job.name, approved=True)

    assert result["status"] == "approval_required"
    assert result["approval_error"] == "expired"


def test_project_status_and_handshake_advertise_version_and_schema(tmp_path):
    service, job = _saved_job(tmp_path, risk="low")
    status = service.project_status(str(tmp_path / "project"))
    assert status["server_version"] == __version__
    assert status["plan_schema"] == PLAN_SCHEMA

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def handshake():
        # The SDK filters inherited environment variables for the child process.
        # Point it at this checkout even when the interpreter has another editable install.
        params = StdioServerParameters(command=sys.executable, args=["-m", "vanguard.mcp_server"],
                                       cwd=str(tmp_path),
                                       env={"PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")})
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                initialized = await session.initialize()
                return initialized.serverInfo.version

    assert asyncio.run(handshake()) == __version__


def test_dry_run_prints_resolved_commands_and_creates_nothing(tmp_path, capsys):
    root = tmp_path / "harness"
    root.mkdir()
    config = root / "harness.toml"
    config.write_text('[profiles.lmstudio]\nbackend = "local"\n', encoding="utf-8")
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(_plan()), encoding="utf-8")
    repo = tmp_path / "project"
    repo.mkdir()
    run_dir = tmp_path / "run"

    code = cli.main(["--config", str(config), "run", str(plan_path), "--repo", str(repo),
                     "--run-dir", str(run_dir), "--dry-run"])
    report = json.loads(capsys.readouterr().out)

    assert code == 0
    assert report["status"] == "dry-run"
    assert report["would_dispatch"] is False
    assert report["tasks"][0]["checks"][0][0] == sys.executable
    assert report["writable_paths"] == ["hello.txt"]
    assert report["environment"]["checks_inherit_env"] is False
    assert report["approval"]["required"] is False
    assert not run_dir.exists()


def test_shared_file_reads_return_content_and_missing_default(tmp_path):
    path = tmp_path / "state.json"
    path.write_text('{"status": "running"}', encoding="utf-8")
    assert storage.read_text(path) == '{"status": "running"}'
    assert storage.read_json(path) == {"status": "running"}
    assert storage.read_json(tmp_path / "missing.json", default={"ok": False}) == {"ok": False}


@pytest.mark.skipif(os.name != "nt", reason="FILE_SHARE_DELETE is Windows-specific")
def test_shared_read_does_not_block_atomic_replace(tmp_path):
    import threading
    import time

    path = tmp_path / "state.json"
    storage.save_json(path, {"round": 0})
    stop = threading.Event()
    failures = []

    def reader():
        while not stop.is_set():
            try:
                storage.read_json(path, default={})
            except OSError as error:  # pragma: no cover - only on a real regression
                failures.append(error)
                return
            time.sleep(0.001)

    worker = threading.Thread(target=reader)
    worker.start()
    try:
        for round_number in range(200):
            storage.save_json(path, {"round": round_number})
    finally:
        stop.set()
        worker.join(timeout=5)
    assert failures == []
    assert storage.read_json(path) == {"round": 199}


def test_malformed_approval_file_is_reported_not_raised(tmp_path):
    service, job = _saved_job(tmp_path, risk="high")
    (job / "approval.json").write_text("{not json", encoding="utf-8")

    result = service.run_task(job.name, approved=True)

    assert result["status"] == "approval_required"
    assert result["approval_error"] == "malformed"


def test_process_identity_detects_a_reused_pid():
    creation = process_identity(os.getpid())
    assert isinstance(creation, int)
    assert process_alive(os.getpid(), creation) is True
    assert process_alive(os.getpid(), creation + 1) is False


def test_linux_stat_parser_handles_spaces_and_parentheses_in_comm():
    from vanguard.process import _linux_start_time

    # Fields after the final ')' start at field 3 (state); field 22 is the 20th item.
    fields = ["S"] + ["0"] * 18 + ["123456"] + ["0"] * 10
    stat = f"1234 (my (odd) proc) {' '.join(fields)}\n"
    assert _linux_start_time(stat) == 123456
    assert _linux_start_time("not a stat line") is None
    assert _linux_start_time("1234 (x) S") is None


def test_posix_liveness_compares_recorded_creation_time(monkeypatch):
    import vanguard.process as process

    monkeypatch.setattr(process.os, "name", "posix")
    monkeypatch.setattr(process.os, "kill", lambda pid, sig: None)
    monkeypatch.setattr(process, "process_identity", lambda pid: 555)
    assert process.process_alive(1234, 555) is True
    assert process.process_alive(1234, 556) is False
    assert process.process_alive(1234, "bad") is False


def test_ps_creation_time_parses_lstart_and_handles_failures(monkeypatch):
    import vanguard.process as process

    class Result:
        returncode = 0
        stdout = "Mon Dec 16 10:32:12 2026\n"

    monkeypatch.setattr(process.subprocess, "run", lambda *a, **k: Result())
    assert isinstance(process._ps_creation_time(1234), int)

    Result.returncode = 1
    Result.stdout = ""
    assert process._ps_creation_time(1234) is None


def test_process_identity_dispatches_to_linux_start_time(monkeypatch):
    import vanguard.process as process

    monkeypatch.setattr(process.os, "name", "posix")
    monkeypatch.setattr(process.sys, "platform", "linux")
    monkeypatch.setattr(process, "_linux_creation_time", lambda pid: 777)
    assert process.process_identity(os.getpid()) == 777


def test_packaged_install_detection_uses_the_package_location(monkeypatch):
    from vanguard import paths

    monkeypatch.setattr(paths, "package_dir",
                        lambda: Path("C:/venv/Lib/site-packages/vanguard"))
    assert paths.is_packaged_install() is True
    monkeypatch.setattr(paths, "package_dir", lambda: Path("C:/repo/src/vanguard"))
    assert paths.is_packaged_install() is False


def test_pyproject_and_cli_share_one_version():
    root = Path(__file__).resolve().parents[1]
    import tomllib

    pyproject = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["dynamic"] == ["version"]
    assert "version" not in pyproject["project"]
    result = subprocess.run([sys.executable, "-m", "vanguard", "--version"], cwd=root,
                            capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert result.returncode == 0
    assert result.stdout.strip() == f"vanguard-harness {__version__}"


def test_release_verifier_passes_on_checkout():
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run([sys.executable, "tools/verify_release.py"], cwd=root,
                            capture_output=True, text=True, encoding="utf-8", timeout=120)
    report = json.loads(result.stdout)
    assert result.returncode == 0, report
    assert report["ok"] is True


def test_connect_check_reports_a_stale_server_version(monkeypatch, tmp_path, capsys):
    from vanguard import client_setup

    root = tmp_path / "harness"
    root.mkdir()
    (root / "harness.toml").write_text('[profiles.lmstudio]\nbackend = "local"\n', encoding="utf-8")
    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr(client_setup, "_registration", lambda *a, **k: ("registered", "configured"))
    monkeypatch.setattr(client_setup, "_probe_stdio",
                        lambda *a, **k: ("passed", {"server_version": "0.11.0"}))
    monkeypatch.setattr(client_setup, "require_mcp", lambda: True)
    fake_cli = root / "codex.exe"
    fake_cli.write_text("", encoding="utf-8")
    monkeypatch.setattr(client_setup, "_codex_executable", lambda *a: str(fake_cli))

    result = client_setup.check_connection("codex", root, home=home)

    assert result["handshake"] == "version-mismatch"
    assert result["server_version"] == "0.11.0"
    assert result["version_match"] is False
    assert __version__ in result["next"]
