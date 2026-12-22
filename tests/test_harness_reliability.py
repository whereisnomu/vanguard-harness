import json
from contextlib import nullcontext

import pytest

from vanguard.agents import messages_for


@pytest.mark.parametrize("backend", ["codex", "hermes"])
def test_external_prompts_contain_full_spec_without_local_tools(tmp_path, monkeypatch, backend):
    import vanguard.agents as agents

    spec = "A" * 5000 + " decisive requirement"
    task = {"id": "slice", "prompt": "Implement", "paths": ["src/"], "checks": [["check"]]}
    captured = {}
    def fake_run(argv, cwd, timeout, **kwargs):
        captured["prompt"] = kwargs["input_text"]
        return {"code": 0, "output": "done", "seconds": 0}
    monkeypatch.setattr(agents, "run", fake_run)
    monkeypatch.setattr(agents, "hermes_config_preflight", lambda *args: {"ready": True})
    (tmp_path / "evidence").mkdir()
    worker = agents.CodexWorker() if backend == "codex" else agents.HermesWorker("hermes", tmp_path)
    worker(task, tmp_path, {"spec": spec, "run_dir": tmp_path})
    assert "decisive requirement" in captured["prompt"]
    assert "read_context" not in captured["prompt"]


def test_local_prompt_retains_context_tool(tmp_path):
    task = {"id": "slice", "prompt": "Implement", "paths": ["src/"], "checks": [["check"]]}
    messages = messages_for(task, tmp_path, {"spec": "A spec"})
    assert "read_context" in messages[0]["content"]


def test_container_check_is_readonly_offline_and_never_falls_back(tmp_path, monkeypatch):
    import vanguard.check_runtime as runtime

    calls = []

    def fake_run(argv, cwd, timeout, **kwargs):
        calls.append((argv, cwd, kwargs))
        return {"code": 125, "output": "daemon unavailable", "timeout": False}

    monkeypatch.setattr(runtime, "run", fake_run)
    monkeypatch.setattr(runtime, "snapshot_workspace", lambda directory: nullcontext(tmp_path))
    result = runtime.run_container_check(["{python}", "-m", "pytest"], tmp_path, 15, {"image": "python:3.12"})
    assert result["code"] == 125
    assert len(calls) == 1
    argv, _, kwargs = calls[0]
    assert argv[0] == "docker" and argv[1] == "--host" and argv[3] == "run"
    assert argv[2].startswith(("npipe://", "unix://"))
    assert "--pull=never" in argv and "--read-only" in argv
    assert argv[argv.index("--network") + 1] == "none"
    assert any("target=/workspace,readonly" in part for part in argv)
    assert argv[argv.index("--entrypoint") + 1:] == ["python", "python:3.12", "-m", "pytest"]
    assert kwargs["inherit_env"] is False


def test_container_settings_fail_closed():
    from vanguard.check_runtime import validate_check_settings

    with pytest.raises(ValueError):
        validate_check_settings({"backend": "container"})
    with pytest.raises(ValueError):
        validate_check_settings({"backend": "container", "image": "--privileged"})
    with pytest.raises(ValueError):
        validate_check_settings({"backend": "typo"})


def test_snapshot_excludes_private_files(tmp_path, monkeypatch):
    import vanguard.check_runtime as runtime

    (tmp_path / "source.py").write_text("print(1)", encoding="utf-8")
    (tmp_path / ".env").write_text("secret", encoding="utf-8")
    monkeypatch.setattr(runtime, "git_bytes", lambda *args: b"source.py\0.env\0")
    with runtime.snapshot_workspace(tmp_path) as snapshot:
        assert (snapshot / "source.py").read_text(encoding="utf-8") == "print(1)"
        assert not (snapshot / ".env").exists()
    assert not snapshot.exists()


def test_compare_runs_uses_first_acceptance_and_rejects_mismatched_baselines(tmp_path):
    import hashlib
    from vanguard.run_comparison import compare_runs

    plan = {"tasks": [{"id": "slice", "checks": [["check"]]}]}
    fingerprint = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()

    def make_run(name, code, base):
        root = tmp_path / name
        (root / "evaluation/slice").mkdir(parents=True)
        (root / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        (root / "state.json").write_text(json.dumps({
            "run_id": name, "plan_hash": fingerprint, "base": base, "status": "complete",
            "tasks": {"slice": {"status": "merged", "attempt": 1}},
        }), encoding="utf-8")
        (root / "evaluation/slice/1.json").write_text(json.dumps({
            "schema_version": 1, "run_id": name, "task_id": "slice", "attempt": 1,
            "events": [
                {"phase": "acceptance", "operation": 0, "status": "completed", "code": code},
                {"phase": "verification_repair", "kind": "worker", "status": "incomplete"},
                {"phase": "acceptance", "operation": 0, "status": "completed", "code": 0},
            ],
        }), encoding="utf-8")
        return root

    first = make_run("first", 1, "base")
    second = make_run("second", 0, "base")
    report = compare_runs([first, second])
    assert report["comparable"] is True
    assert [r["first_pass"]["passed"] for r in report["runs"]] == [0, 1]
    (first / "evaluation/slice/2.json").write_text(json.dumps({
        "schema_version": 1, "run_id": "first", "task_id": "slice", "attempt": 2,
        "events": [{"phase": "verification_repair", "kind": "worker", "status": "incomplete"}],
    }), encoding="utf-8")
    assert compare_runs([first, second])["runs"][0]["tasks"][0]["repair_calls_observed"] == 2
    other = make_run("other", 0, "different")
    assert compare_runs([first, other])["comparable"] is False


def test_checkpoint_rejects_modified_spec_and_handoff_keeps_evidence(tmp_path):
    from vanguard.sessions import Session

    work = tmp_path / "work"
    work.mkdir()
    (work / "source.py").write_text("value = 1", encoding="utf-8")
    task = {"id": "slice", "title": "Slice", "paths": ["source.py"]}
    context = {"run_dir": tmp_path / "run", "spec": "Keep the exact requirement"}
    session = Session(task, work, context, [])
    session.track("source.py")
    handoff = session.handoff()
    assert handoff["immutable_facts"]["spec_sha256"]
    assert handoff["immutable_facts"]["observed_files"][0]["path"] == "source.py"
    (session.root / "SPEC.md").write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="specification"):
        Session(task, work, context, [])


def test_local_worker_uses_controller_check_executor(tmp_path):
    from vanguard.agents import LocalWorker

    calls = []

    def check(argv, cwd, timeout):
        calls.append((argv, cwd, timeout))
        return {"code": 0}

    worker = LocalWorker(None)
    result = worker.dispatch("run_check", {"index": 0}, {"checks": [["check"]]},
                             tmp_path, {"timeout": 12, "run_check": check})
    assert result["code"] == 0
    assert calls == [(["check"], tmp_path, 12)]


def test_container_policy_cannot_inherit_environment():
    from vanguard.check_runtime import check_policy

    with pytest.raises(ValueError, match="inherit"):
        check_policy({"backend": "container", "image": "python:3.12"}, inherit_env=True)
    assert check_policy({})["backend"] == "native"
