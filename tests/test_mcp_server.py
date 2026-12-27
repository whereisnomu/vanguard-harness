import asyncio
import hashlib
import json
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import Implementation

from vanguard.analyzer import analyze_project
from vanguard.mcp_server import VanguardMCPService, create_server, job_directory, requires_user_approval
from vanguard.launcher import create_project
from vanguard.process import git


def test_high_and_unassessed_plans_require_user_approval():
    assert requires_user_approval({})
    assert requires_user_approval({"risk_review": {"risk": "unassessed", "human_gate_required": False}})
    assert requires_user_approval({"risk_review": {"risk": "high", "human_gate_required": True}})


def test_moderate_plan_without_human_gate_can_run_from_explicit_user_request():
    plan = {"risk_review": {"risk": "moderate", "human_gate_required": False}}
    assert not requires_user_approval(plan)


def test_job_lookup_accepts_only_existing_ids_below_the_vanguard_root(tmp_path):
    jobs = tmp_path / ".vanguard" / "jobs"
    job = jobs / "a1b2c3d4e5f6"
    job.mkdir(parents=True)
    (job / "lifecycle.json").write_text("{}", encoding="utf-8")

    assert job_directory(tmp_path, "a1b2c3d4e5f6") == job.resolve()
    with pytest.raises(ValueError, match="task ID"):
        job_directory(tmp_path, "../secrets")
    with pytest.raises(ValueError, match="task ID"):
        job_directory(tmp_path, "../../a1b2c3d4e5f6")


def test_mcp_catalog_exposes_client_agnostic_task_and_research_tools():
    server = create_server(VanguardMCPService(root="."))
    catalog = asyncio.run(server.list_tools())

    names = {tool.name for tool in catalog}
    assert names == {
        "vanguard_client_info",
        "vanguard_analyze_project",
        "vanguard_workflows",
        "vanguard_formalize",
        "vanguard_goal_start",
        "vanguard_goal_show",
        "vanguard_goal_report",
        "vanguard_document_render",
        "vanguard_build_prepare",
        "vanguard_project_status",
        "vanguard_project_view",
        "vanguard_project_events",
        "vanguard_project_integrate",
        "vanguard_coordination_status",
        "vanguard_monitor_status",
        "vanguard_monitor_alerts",
        "vanguard_stop_task",
        "vanguard_steer_task",
        "vanguard_check_log",
        "vanguard_list_tasks",
        "vanguard_sessions_list",
        "vanguard_sessions_show",
        "vanguard_sessions_search",
        "vanguard_sessions_handoff",
        "vanguard_prepare_task",
        "vanguard_verify_citations",
        "vanguard_explain_policy",
        "vanguard_revise_task",
        "vanguard_run_task",
        "vanguard_task_status",
        "vanguard_resume_task",
        "vanguard_research_init",
        "vanguard_research_status",
        "vanguard_research_validate",
        "vanguard_research_web",
        "vanguard_usage_report",
        "vanguard_trace_report",
        "vanguard_diff_review",
        "vanguard_provenance_report",
        "vanguard_budget_report",
        "vanguard_step_reviews",
        "vanguard_outcomes",
        "vanguard_scorecard",
        "vanguard_release_status",
        "vanguard_capabilities",
        "vanguard_app_config_status",
    }


def test_research_validate_resolves_portable_repo_path_from_selected_project(tmp_path, monkeypatch):
    root = tmp_path / "vanguard"
    root.mkdir()
    (root / "harness.toml").write_text("", encoding="utf-8")
    repo = create_project(tmp_path / "project")
    service = VanguardMCPService(root=root)
    slug = "portable-workspace"
    service.research_init(repo, slug, "Validate a portable workspace")

    state_path = repo / "research" / slug / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["repo"] = "."
    state_path.write_text(json.dumps(state), encoding="utf-8")
    monkeypatch.chdir(root)

    result = service.research_validate(repo, slug)

    assert result["valid"] is True
    assert result["id"] == slug


def test_research_validate_rejects_workspace_bound_to_another_absolute_repo(tmp_path):
    root = tmp_path / "vanguard"
    root.mkdir()
    (root / "harness.toml").write_text("", encoding="utf-8")
    repo = create_project(tmp_path / "project")
    other_repo = create_project(tmp_path / "other-project")
    service = VanguardMCPService(root=root)
    slug = "foreign-workspace"
    service.research_init(repo, slug, "Validate a foreign workspace binding")

    state_path = repo / "research" / slug / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["repo"] = str(other_repo.resolve())
    state_path.write_text(json.dumps(state), encoding="utf-8")

    with pytest.raises(ValueError, match="belongs to another Git project"):
        service.research_validate(repo, slug)


@pytest.mark.parametrize("default", ["hermes", "lmstudio"])
def test_prepare_task_uses_configured_default_and_returns_durable_goal(tmp_path, monkeypatch, default):
    import vanguard.mcp_server as mcp_server

    root = tmp_path / "vanguard"
    root.mkdir()
    (root / "harness.toml").write_text(
        f'default_profile = "{default}"\n[profiles.hermes]\nbackend = "hermes"\nprovider = "openai-codex"\n'
        '[profiles.lmstudio]\nbackend = "local"\n', encoding="utf-8")
    repo = create_project(tmp_path / "project")
    (root / ".vanguard" / "jobs" / "a1b2c3d4e5f6").mkdir(parents=True)
    plan = {"name": "Greeting", "goal": {"objective": "Create greeting",
            "success_criteria": ["greeting.txt exists"], "status": "active",
            "next_action": "write", "source": "user-request"},
            "spec": "Create greeting.txt", "risk_review": {"risk": "low",
            "human_gate_required": False}, "tasks": [{"id": "write", "title": "Write greeting",
            "paths": ["greeting.txt"], "checks": [["python", "-c", "pass"]]}]}
    seen = {}
    monkeypatch.setattr(mcp_server, "planner_for",
                        lambda selected, cfg, harness_root, cwd: seen.update(selected=selected) or object())
    monkeypatch.setattr(mcp_server, "prepare_request", lambda repo, request, jobs, planner, backend, model, **_: (
        seen.update(backend=backend) or {"job_dir": jobs / "a1b2c3d4e5f6",
            "plan_path": jobs / "a1b2c3d4e5f6" / "plan.json",
            "lifecycle_path": jobs / "a1b2c3d4e5f6" / "lifecycle.json", "plan": plan}))

    identity = {"client": "pi", "source": "mcp-initialize"}
    from vanguard.goals import GoalStore

    goal = GoalStore(root / ".vanguard/goals").create(repo, "Create greeting")
    result = mcp_server.VanguardMCPService(root=root).prepare_task(
        repo, "Create greeting", client_identity=identity, goal_id=goal["id"])

    assert seen["backend"] == default
    assert seen["selected"]["backend"] == {"hermes": "hermes", "lmstudio": "local"}[default]
    assert result["goal_id"] == goal["id"]
    assert result["profile"] == default
    assert result["goal_id"] == goal["id"]
    assert result["plan"]["goal"]["objective"] == "Create greeting"
    assert result["client_identity"] == identity
    saved = root / ".vanguard" / "jobs" / "a1b2c3d4e5f6" / "client-identity.json"
    assert json.loads(saved.read_text(encoding="utf-8")) == identity


def test_stdio_server_executes_git_tools_without_blocking_its_transport(tmp_path):
    repo = create_project(tmp_path / "project")

    async def status():
        import os
        environment = dict(os.environ)
        source = str(__import__("pathlib").Path(__file__).resolve().parents[1] / "src")
        site = str(__import__("pathlib").Path(__import__("mcp").__file__).resolve().parents[1])
        environment["PYTHONPATH"] = os.pathsep.join([source, site, site + "/win32", site + "/win32/lib",
                                                       environment.get("PYTHONPATH", "")])
        environment["PATH"] = site + "/pywin32_system32" + os.pathsep + environment.get("PATH", "")
        parameters = StdioServerParameters(command=sys.executable, args=["-m", "vanguard.mcp_server"],
                                           env=environment,
                                           cwd=str(tmp_path))
        async with stdio_client(parameters) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                result = await session.list_tools()
                assert "vanguard_project_status" in {tool.name for tool in result.tools}
                assert "vanguard_usage_report" in {tool.name for tool in result.tools}
                assert "vanguard_outcomes" in {tool.name for tool in result.tools}
                assert "vanguard_scorecard" in {tool.name for tool in result.tools}
                assert {"vanguard_workflows", "vanguard_build_prepare", "vanguard_research_init",
                        "vanguard_analyze_project", "vanguard_document_render"} <= {tool.name for tool in result.tools}
                workflows = await session.call_tool("vanguard_workflows", {})
                assert "build" in json.loads(workflows.content[0].text)
                analyzer_tool = next(tool for tool in result.tools if tool.name == "vanguard_analyze_project")
                assert analyzer_tool.annotations.readOnlyHint is True
                analysis = await asyncio.wait_for(
                    session.call_tool("vanguard_analyze_project", {"repo_path": str(repo)}), timeout=15,
                )
                report = json.loads(analysis.content[0].text)
                assert report["rubric_version"] == "vanguard-ai-analyzer/1.0.0"
                assert report["findings"]
                assert report == analyze_project(str(repo))
                response = await asyncio.wait_for(
                    session.call_tool("vanguard_project_status", {"repo_path": str(repo)}), timeout=5,
                )
                return json.loads(response.content[0].text)

    result = asyncio.run(status())

    assert result["repo"] == str(repo.resolve())
    assert result["branch"] == "main"
    assert result["clean"] is True


def test_stdio_identifies_the_initialized_client():
    async def identify():
        parameters = StdioServerParameters(command=sys.executable, args=["-m", "vanguard.mcp_server"])
        async with stdio_client(parameters) as (reader, writer):
            async with ClientSession(reader, writer, client_info=Implementation(
                name="opencode", version="1.0.0"
            )) as session:
                await session.initialize()
                response = await session.call_tool("vanguard_client_info", {})
                return json.loads(response.content[0].text)

    result = asyncio.run(identify())
    assert result["client"] == "opencode"
    assert result["source"] == "mcp-initialize"


def test_risky_saved_plan_does_not_start_until_approved(tmp_path):
    calls = []

    class FakeProcess:
        pid = 1234

    def spawn(argv, **options):
        calls.append((argv, options))
        return FakeProcess()

    service, job = _saved_job(tmp_path, risk="high", spawn=spawn)

    result = service.run_task(job.name)

    assert result["status"] == "approval_required"
    assert result["task_id"] == job.name
    assert calls == []


def test_approved_plan_starts_a_detached_argv_worker_and_persists_pid(tmp_path):
    calls = []

    class FakeProcess:
        pid = 4321

    def spawn(argv, **options):
        calls.append((argv, options))
        return FakeProcess()

    service, job = _saved_job(tmp_path, risk="high", spawn=spawn)

    result = service.run_task(job.name, approved=True)

    assert result["status"] == "running"
    assert not (job / "approval.json").exists()
    assert result["task_id"] == job.name
    argv, options = calls[0]
    import sys
    from pathlib import Path

    assert argv[0] == str(Path(sys.executable).absolute())
    assert "-m" in argv and "vanguard.cli" in argv and "worker-run" in argv
    assert options["shell"] is False
    assert options["stdin"] is not None
    assert (job / "worker.json").is_file()
    assert json.loads((job / "worker.json").read_text(encoding="utf-8"))["pid"] == 4321


def test_blocked_coordination_run_can_be_requeued_after_bounded_wait(tmp_path):
    calls = []

    class FakeProcess:
        pid = 8765

    def spawn(argv, **options):
        calls.append((argv, options))
        return FakeProcess()

    service, job = _saved_job(tmp_path, risk="low", spawn=spawn)
    run_dir = tmp_path / ".vanguard" / "runs" / job.name
    run_dir.mkdir(parents=True)
    (run_dir / "coordination.json").write_text(json.dumps({"status": "blocked"}), encoding="utf-8")
    lifecycle = json.loads((job / "lifecycle.json").read_text(encoding="utf-8"))
    lifecycle["phase"] = "failed"
    (job / "lifecycle.json").write_text(json.dumps(lifecycle), encoding="utf-8")

    result = service.run_task(job.name)

    assert result["status"] == "running"
    assert calls[0][0][-2:] == ["worker-run", str(job)]


def test_task_status_prefers_durable_run_state_over_stale_lifecycle_phase(tmp_path):
    service, job = _saved_job(tmp_path, risk="low")
    run_dir = tmp_path / ".vanguard" / "runs" / job.name
    run_dir.mkdir(parents=True)
    (run_dir / "state.json").write_text(json.dumps({
        "status": "paused",
        "tasks": {"spec": {"status": "complete"}, "tests": {"status": "paused"}},
    }), encoding="utf-8")

    result = service.task_status(job.name)

    assert result["status"] == "paused"
    assert result["tasks"] == {"spec": "complete", "tests": "paused"}
    assert result["run_dir"] == str(run_dir.resolve())


def test_usage_report_is_read_only_and_scoped_to_the_task_project(tmp_path):
    service, job = _saved_job(tmp_path, risk="low")
    repo = tmp_path / "project"
    run_dir = tmp_path / ".vanguard" / "runs" / job.name
    evidence = run_dir / "evidence"
    evidence.mkdir(parents=True)
    (run_dir / "state.json").write_text(json.dumps({
        "status": "complete",
        "repo": str(repo.resolve()),
        "tasks": {"implementation": {"status": "merged", "worker": {"backend": "codex"}}},
    }), encoding="utf-8")
    usage = {"input_tokens": 90, "cached_input_tokens": 40, "output_tokens": 7,
             "reasoning_output_tokens": 2}
    event = {"type": "turn.completed", "usage": usage}
    (evidence / "codex-implementation-1.json").write_text(
        json.dumps({"code": 0, "output": json.dumps(event) + "\n"}), encoding="utf-8")

    report = service.usage_report(str(repo), job.name)

    assert report["status"] == "complete"
    assert report["codex_cli_usage"]["total_tokens"] == 97
    assert report["tasks"]["implementation"]["codex_cli_usage"]["cached_input_tokens"] == 40

    from vanguard.launcher import create_project
    other_repo = create_project(tmp_path / "other-project")
    with pytest.raises(ValueError, match="another Git project"):
        service.usage_report(str(other_repo), job.name)


def test_monitor_and_steering_are_scoped_to_the_task_project(tmp_path):
    service, job = _saved_job(tmp_path, risk="low")
    repo = tmp_path / "project"
    run_dir = tmp_path / ".vanguard" / "runs" / job.name
    run_dir.mkdir(parents=True)
    (run_dir / "state.json").write_text(json.dumps({
        "repo": str(repo.resolve()), "status": "running",
        "tasks": {"edit": {"status": "running", "attempt": 1}},
    }), encoding="utf-8")
    (run_dir / "plan.json").write_text(json.dumps({"tasks": [{"id": "edit"}]}), encoding="utf-8")
    (run_dir / "runtime.json").write_text(json.dumps({"selected": {"backend": "local"}}), encoding="utf-8")
    assert service.monitor_status(str(repo))["runs"][0]["status"] == "running"
    assert service.steer_task(str(repo), job.name, "edit", "Inspect tests")["status"] == "queued"
    from vanguard.launcher import create_project
    other_repo = create_project(tmp_path / "other-project")
    assert service.monitor_status(str(other_repo))["runs"] == []
    with pytest.raises(ValueError, match="another Git project"):
        service.steer_task(str(other_repo), job.name, "edit", "Inspect tests")


def test_resume_refuses_a_plan_changed_after_approval(tmp_path):
    service, job = _saved_job(tmp_path, risk="low")
    run_dir = tmp_path / ".vanguard" / "runs" / job.name
    run_dir.mkdir(parents=True)
    (run_dir / "state.json").write_text(json.dumps({"status": "paused", "tasks": {}}), encoding="utf-8")
    (job / "plan.json").write_text('{"name":"changed","risk_review":{"risk":"low",'
                                   '"human_gate_required":false}}', encoding="utf-8")

    with pytest.raises(ValueError, match="changed after review"):
        service.resume_task(job.name)


def test_resume_with_missing_profile_requires_explicit_choice(tmp_path, monkeypatch):
    service, job = _saved_job(tmp_path, risk="low")
    run_dir = tmp_path / ".vanguard" / "runs" / job.name
    run_dir.mkdir(parents=True)
    (run_dir / "state.json").write_text('{"status": "paused"}', encoding="utf-8")
    launches = []
    monkeypatch.setattr(service, "_launch", lambda task_id, args, mode: launches.append((args, mode)))

    with pytest.raises(ValueError, match="Specify --profile explicitly"):
        service.resume_task(job.name)
    assert launches == []

    service.resume_task(job.name, profile="codex")
    assert launches == [(["resume", str(run_dir), "--profile", "codex"], "resume")]


def test_resume_recovers_running_state_when_worker_process_is_gone(tmp_path, monkeypatch):
    service, job = _saved_job(tmp_path, risk="low")
    run_dir = tmp_path / ".vanguard" / "runs" / job.name
    run_dir.mkdir(parents=True)
    (run_dir / "state.json").write_text(json.dumps({
        "status": "running",
        "tasks": {"record": {"status": "running", "attempt": 1}},
    }), encoding="utf-8")
    (run_dir / "runtime.json").write_text(json.dumps({
        "selected": {
            "backend": "hermes",
            "executable": "hermes.exe",
            "home": "hermes-home",
            "model": "gpt-6.2-sol",
            "provider": "openai-codex",
        },
    }), encoding="utf-8")
    (job / "worker.json").write_text(json.dumps({"pid": 987654321}), encoding="utf-8")
    monkeypatch.setattr("vanguard.job_status.process_alive", lambda *args: False)
    launches = []
    monkeypatch.setattr(
        service,
        "_launch",
        lambda task_id, args, mode: launches.append((task_id, args, mode)),
    )

    result = service.resume_task(job.name, retry_failed=True)

    assert result is None
    assert launches == [(
        job.name,
        ["resume", str(run_dir), "--retry-failed"],
        "resume",
    )]


def _saved_job(root, *, risk, spawn=None):
    root.mkdir(parents=True, exist_ok=True)
    (root / "harness.toml").write_text('[profiles.codex]\nbackend = "codex"\n', encoding="utf-8")
    repo = root / "project"
    repo.mkdir()
    (repo / "README.md").write_text("# Fixture\n", encoding="utf-8")
    git(repo, "init", "-b", "main")
    git(repo, "add", "README.md")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-m", "init")
    jobs = root / ".vanguard" / "jobs"
    job = jobs / "a1b2c3d4e5f6"
    job.mkdir(parents=True)
    plan = {"name": "Example", "risk_review": {
        "risk": risk, "human_gate_required": risk in {"high", "unassessed"},
    }}
    plan_bytes = (json.dumps(plan) + "\n").encode()
    (job / "plan.json").write_bytes(plan_bytes)
    (job / "lifecycle.json").write_text(json.dumps({
        "job_id": job.name,
        "repo": str(repo.resolve()),
        "plan_sha256": hashlib.sha256(plan_bytes).hexdigest(),
        "base_head": git(repo, "rev-parse", "HEAD"),
        "backend": "codex",
        "phase": "planned",
    }), encoding="utf-8")
    return VanguardMCPService(root=root, popen_factory=spawn), job

def test_stdio_goal_tools_share_the_same_project_record(tmp_path):
    import os

    repo = create_project(tmp_path / "project")
    config = tmp_path / "harness.toml"
    config.write_text("", encoding="utf-8")
    environment = {**os.environ, "VANGUARD_CONFIG": str(config)}

    async def exercise():
        parameters = StdioServerParameters(command=sys.executable, args=["-m", "vanguard.mcp_server"],
                                           env=environment, cwd=str(tmp_path))
        async with stdio_client(parameters) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                async def call(name, arguments):
                    response = await session.call_tool(name, arguments)
                    return json.loads(response.content[0].text)

                goal = await call("vanguard_goal_start", {"repo_path": str(repo), "request": "Inspect project"})
                args = {"repo_path": str(repo), "goal_id": goal["id"]}
                assert (await call("vanguard_goal_show", args))["objective"] == "Inspect project"
                result = await call("vanguard_goal_report", {**args, "status": "completed",
                    "success_criteria": ["Inspection delivered"], "evidence": "Report sent to user"})
                assert result["status"] == "completed"
                assert result["verification"] == "client-reported"

    asyncio.run(exercise())
