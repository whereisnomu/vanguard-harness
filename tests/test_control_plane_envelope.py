"""Envelope contract through the ordinary run and resume entry points."""

import hashlib
import json

import pytest

from test_continuation import make_project
from test_runner import contract, task, worker
from vanguard import cli
from vanguard.runner import Orchestrator
from vanguard.sessions import WorkPaused, checkpoint_path


@pytest.fixture
def repo(tmp_path):
    return make_project(tmp_path)


def digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def test_cli_persists_complete_envelope_before_worker(repo, tmp_path, monkeypatch):
    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "1")
    run_dir = tmp_path / "run"
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(contract([task("one")])), encoding="utf-8")
    seen = []

    def dispatch(current, directory, context):
        assert (run_dir / "envelope.json").is_file(), "envelope must exist before dispatch"
        saved = json.loads((run_dir / "envelope.json").read_text(encoding="utf-8"))
        seen.append(saved)
        assert context["envelope"] == saved["tasks"]["one"]
        return worker(current, directory, context)

    monkeypatch.setattr(cli, "worker_for", lambda *args: dispatch)
    argv = ["run", str(path), "--repo", str(repo), "--run-dir", str(run_dir), "--profile", "lmstudio"]
    cfg, _ = cli.config(cli.parser().parse_args(argv))
    code = cli.main(argv)
    state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
    assert code == 0, state["tasks"]["one"].get("error")
    saved, = seen
    plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
    envelope = saved["tasks"]["one"]
    assert envelope == {
        "version": 1, "run_id": state["run_id"], "task_id": "one",
        "goal_sha256": digest(plan["goal"]), "spec_sha256": digest(plan["spec"]),
        "risk_tier": "unassessed", "data_class": "unclassified",
        "allowed_paths": ["one.txt"], "allowed_tools": envelope["allowed_tools"],
        "backend": "local", "provider": None, "model": None, "model_version": None,
        "policy_version": 1,
        "budgets": {"check_timeout_seconds": cfg.get("check_timeout", 120), "worker_timeout_seconds": 120,
                    "max_retries": None, "max_cost": None},
        "rollback_target": state["base"],
    }
    assert {"write_file", "run_check", "save_progress"} <= set(envelope["allowed_tools"])
    assert saved["version"] == 1


@pytest.mark.parametrize("field,value", [
    ("data_class", []), ("max_retries", -1), ("max_retries", True), ("max_cost", float("inf")),
])
def test_invalid_controls_fail_before_dispatch(repo, tmp_path, monkeypatch, field, value):
    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "1")
    plan = contract([task("one")])
    plan["control_plane"] = {field: value}
    with pytest.raises(ValueError, match=field):
        Orchestrator(repo, plan, tmp_path / "run", worker=worker).execute()
    assert not (tmp_path / "run" / "workers").exists()


def test_noncanonical_scope_fails_before_dispatch(repo, tmp_path, monkeypatch):
    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "1")
    plan = contract([task("one", paths=["./one.txt"])])
    with pytest.raises(ValueError, match="allowed_paths"):
        Orchestrator(repo, plan, tmp_path / "run", worker=worker).execute()
    assert not (tmp_path / "run" / "workers").exists()


def test_cli_retry_restores_effective_route(repo, tmp_path, monkeypatch):
    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "1")
    monkeypatch.setattr(cli, "authorize_codex", lambda *args: None)
    run_dir = tmp_path / "run"
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(contract([task("one")])), encoding="utf-8")
    routes = []
    endpoint = "https://synthetic-endpoint.invalid/v1"

    def make_worker(route, *args):
        routes.append(route)
        assert route["backend"] == "local"
        assert route["model"] == "synthetic-model"
        assert route["base_url"] == endpoint
        if len(routes) == 1:
            def pause(*args):
                raise WorkPaused("fixture pause")
            return pause
        return worker

    monkeypatch.setattr(cli, "worker_for", make_worker)
    assert cli.main(["run", str(path), "--repo", str(repo), "--run-dir", str(run_dir),
                     "--profile", "lmstudio", "--model", "synthetic-model", "--base-url", endpoint]) == 75
    artifact = (run_dir / "envelope.json").read_text(encoding="utf-8")
    assert "synthetic-model" in artifact
    assert endpoint not in artifact
    monkeypatch.delenv("VANGUARD_CONTROL_PLANE")
    resume = ["resume", str(run_dir), "--retry-failed"]
    assert cli.main([*resume, "--base-url", "https://changed.invalid/v1"]) == 1
    assert len(routes) == 1
    assert cli.main(resume) == 0
    assert routes[0] == routes[1]
    assert (run_dir / "envelope.json").read_text(encoding="utf-8") == artifact


@pytest.mark.parametrize("retry", [False, True])
def test_resume_reuses_envelope(repo, tmp_path, monkeypatch, retry):
    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "1")
    run_dir = tmp_path / "run"
    plan = contract([task("one")])
    seen = []

    def pause(current, directory, context):
        seen.append((directory, context.get("envelope")))
        checkpoint = checkpoint_path(run_dir, "one", 1)
        checkpoint.parent.mkdir(parents=True, exist_ok=True)
        checkpoint.touch()
        raise WorkPaused("fixture pause")

    assert Orchestrator(repo, plan, run_dir, worker=pause).execute()["status"] == "paused"
    monkeypatch.delenv("VANGUARD_CONTROL_PLANE")

    def finish(current, directory, context):
        seen.append((directory, context.get("envelope")))
        assert current["paths"] == ["one.txt"]
        return worker(current, directory, context)

    result = Orchestrator(repo, plan, run_dir, worker=finish, resume=True, retry_failed=retry).execute()
    assert result["status"] == "complete"
    assert seen[0][1] is not None
    assert seen[0][1] == seen[1][1]
    assert (seen[0][0] != seen[1][0]) is retry
    assert result["tasks"]["one"]["attempt"] == (2 if retry else 1)
    assert result["tasks"]["one"]["envelope_sha256"] == digest(seen[0][1])


def test_off_resumes_legacy_run(repo, tmp_path, monkeypatch):
    monkeypatch.delenv("VANGUARD_CONTROL_PLANE", raising=False)
    run_dir = tmp_path / "run"
    plan = contract([task("one")])
    first = Orchestrator(repo, plan, run_dir, worker=worker).execute()
    second = Orchestrator(repo, plan, run_dir, worker=worker, resume=True).execute()
    assert first["status"] == second["status"] == "complete"
    assert not (run_dir / "envelope.json").exists()
    assert "envelope_sha256" not in second
    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "1")
    with pytest.raises(ValueError, match="legacy"):
        Orchestrator(repo, plan, run_dir, worker=worker, resume=True).execute()


@pytest.mark.parametrize("change", ["missing", "malformed", "wrong_scope", "wrong_run", "off"])
def test_resume_rejects_corrupt_or_disabled_envelope_before_dispatch(
    repo, tmp_path, monkeypatch, change
):
    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "1")
    run_dir = tmp_path / "run"
    plan = contract([task("one")])

    def pause(*args):
        raise WorkPaused("fixture pause")

    assert Orchestrator(repo, plan, run_dir, worker=pause).execute()["status"] == "paused"
    path = run_dir / "envelope.json"
    assert path.is_file()
    if change == "missing":
        path.unlink()
    elif change == "malformed":
        path.write_text("{", encoding="utf-8")
    elif change == "off":
        monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "0")
    else:
        saved = json.loads(path.read_text(encoding="utf-8"))
        key, value = ("allowed_paths", ["other.txt"]) if change == "wrong_scope" else ("run_id", "0" * 12)
        saved["tasks"]["one"][key] = value
        path.write_text(json.dumps(saved), encoding="utf-8")

    def unexpected(*args):
        pytest.fail("worker was dispatched")

    with pytest.raises(ValueError, match="envelope|Control plane"):
        Orchestrator(repo, plan, run_dir, worker=unexpected, resume=True, retry_failed=True).execute()
