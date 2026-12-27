"""Local stdio MCP adapter for client-agnostic Vanguard workflows."""

import asyncio
import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import Context, FastMCP
from mcp.types import ToolAnnotations

from . import __version__, approvals, gate, paths, requirements_intake as intake
from .analyzer import analyze_project
from .cli import outcome_summary, planner_for, release_status, scorecard_summary, usage_report as build_usage_report
from .client_identity import mcp_client_identity
from .contracts import PLAN_SCHEMA
from .coordination import ProjectCoordinator
from .capabilities import capability_report
from .launcher import codex_account_status, prepare_request
from .process import git, process_identity
from .profiles import authorize_codex, require_resume_profile, resolve_profile, saved_runtime
from .reconciliation import budget_diagnostic, handoff_summary, resume_blocker
from .research import init_workspace, status as research_status, validate_workspace
from .runner import save_json
from .storage import read_text
from .workflow_catalog import workflow_catalog

JOB_ID_RE = approvals.TASK_ID_RE
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)
WRITES = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False,
                         open_world_hint=False)


def _check_opencode_route(selected):
    model = selected.get("model")
    model = model.lower() if isinstance(model, str) else ""
    if (selected.get("backend") == "codex" or
            (selected.get("backend") == "hermes" and
             (not selected.get("provider") or "codex" in selected["provider"].lower())) or
            (selected.get("backend") == "opencode" and
             ("codex" in model or model.startswith("openai/")))):
        raise ValueError("OpenCode cannot route to Codex. Select opencode or an explicit non-Codex profile.")


class VanguardMCPService:
    """Bounded operations over the installed Harness and caller-selected Git projects."""

    def __init__(self, root=None, config_file=None, popen_factory=None):
        root_path = Path(root).expanduser().resolve() if root else None
        if config_file:
            resolved, _ = paths.resolve_config(config_file)
            if resolved is None or not resolved.is_file():
                raise FileNotFoundError(
                    f"No harness.toml at {config_file}. Run `vanguard init`, or pass an existing --config path.")
        elif root_path is not None and (root_path / "harness.toml").is_file():
            # An explicit root is a deployment boundary; honour its configuration.
            resolved = root_path / "harness.toml"
        else:
            resolved, _ = paths.resolve_config(None)
            if resolved is not None and not resolved.is_file():
                resolved = None
        self.config_file = resolved
        # Without any configuration the packaged defaults are active, exactly as in
        # the CLI, and state goes to the user data directory.
        self.root = root_path or (resolved.parent if resolved else paths.data_root())
        self.cfg = (tomllib.loads(resolved.read_text(encoding="utf-8")) if resolved
                    else paths.default_config())
        self.popen_factory = popen_factory or subprocess.Popen

    def project_status(self, repo_path):
        repo = _git_root(repo_path)
        head = git(repo, "rev-parse", "HEAD")
        branch = git(repo, "branch", "--show-current")
        changes = git(repo, "status", "--porcelain=v1").splitlines()
        return {"repo": str(repo), "branch": branch or "(detached)", "head": head,
                "clean": not changes, "uncommitted_entries": len(changes),
                "coordination": self.coordination_status(str(repo))["claims"],
                "server_version": __version__, "plan_schema": PLAN_SCHEMA}

    def app_config_status(self, run_root):
        from .app_adapters import VSCodeSettingsAdapter
        from .app_transactions import AppTransactionJournal

        adapter = VSCodeSettingsAdapter(Path(run_root).expanduser())
        root = adapter.run_root
        record = AppTransactionJournal(root / ".vanguard" / "app-transactions.json")._read()
        rows = [item for item in record["transactions"] if item["adapter"] == adapter.name]
        return {"run_root": str(root), "adapter": adapter.name,
                "transactions": [{"operation_id": item["operation_id"], "target": item["target"],
                                  "status": item["status"], "result": item.get("result")}
                                 for item in rows]}

    def coordination_status(self, repo_path):
        repo = _git_root(repo_path)
        coordinator = ProjectCoordinator(
            self.root / ".vanguard", repo,
            lease_seconds=self.cfg.get("coordination_lease_seconds", 300),
            poll_seconds=self.cfg.get("coordination_poll_seconds", 2),
        )
        return {"repo": str(repo), "claims": coordinator.active_claims(refresh=False)}

    def project_view(self, repo_path):
        from .project_view import project_view

        return project_view(_git_root(repo_path), self.root / ".vanguard/runs")

    def project_events(self, repo_path, cursor=None, limit=50):
        from .project_view import project_events

        return project_events(_git_root(repo_path), cursor, limit, self.root / ".vanguard/runs")

    def project_integrate(self, repo_path, run_ids, timeout=120):
        from .project_integration import integrate_runs

        return integrate_runs(_git_root(repo_path), run_ids, timeout)

    def list_tasks(self, repo_path, limit=20):
        repo = _git_root(repo_path)
        if not 1 <= limit <= 50:
            raise ValueError("limit must be between 1 and 50")
        rows = []
        jobs_root = self.root / ".vanguard" / "jobs"
        if not jobs_root.is_dir():
            return {"repo": str(repo), "tasks": []}
        manifests = list(jobs_root.glob("*/lifecycle.json"))
        manifests.extend(path for path in jobs_root.glob("*/requirements.json")
                         if not (path.parent / "lifecycle.json").exists())
        jobs = sorted(manifests, key=lambda path: path.stat().st_mtime, reverse=True)
        for manifest in jobs:
            lifecycle = _read_json(manifest)
            try:
                task_repo = Path(lifecycle.get("repo", "")).resolve()
            except (OSError, ValueError):
                continue
            if task_repo != repo:
                continue
            if manifest.name == "requirements.json" and (lifecycle.get("completed")
                    or lifecycle.get("route") not in ("mcp", "mcp-research")):
                continue
            row = self.task_status(manifest.parent.name)
            row.pop("request", None)
            rows.append(row)
            if len(rows) >= limit:
                break
        return {"repo": str(repo), "tasks": rows}

    def sessions_list(self, repo_path, client, all_projects=False, limit=20):
        from .client_sessions import list_sessions
        repo = _git_root(repo_path)
        return list_sessions(client, repo, all_projects=all_projects, limit=limit, harness_root=self.root)

    def sessions_show(self, repo_path, client, session_id):
        from .client_sessions import show_session
        repo = _git_root(repo_path)
        return show_session(client, session_id, repo, harness_root=self.root)

    def sessions_search(self, repo_path, query, client="all", content=False, all_projects=False, limit=20):
        from .client_sessions import search_sessions
        repo = _git_root(repo_path)
        return search_sessions(query, repo, client=client, content=content, all_projects=all_projects,
                               limit=limit, harness_root=self.root)

    def sessions_handoff(self, repo_path, client, session_id, target_task):
        from .client_sessions import handoff_preview
        repo = _git_root(repo_path)
        return handoff_preview(client, session_id, repo, target_task, harness_root=self.root)

    def prepare_task(self, repo_path, request, profile=None, client_identity=None, intake_id=None, answers=None,
                     client_model=None, mode="write", goal_id=None):
        repo = _git_root(repo_path)
        if mode == "audit":
            from .audit_snapshot import create_snapshot
            from .goals import audit_goal

            selected_name, selected = resolve_profile(self.cfg, profile)
            goal_id = audit_goal(self.root / ".vanguard/jobs", repo, request, goal_id)
            return {"status": "audit", "repo": str(repo), "profile": selected_name, "goal_id": goal_id,
                    **create_snapshot(repo), "capabilities": capability_report(selected)}
        if mode != "write":
            raise ValueError("Preparation mode must be write or audit")
        if not isinstance(request, str) or not request.strip() or len(request) > 12_000:
            raise ValueError("request must contain 1..12000 characters")
        jobs = self.root / ".vanguard/jobs"
        with intake.resume_lock(jobs, intake_id):
            options = {"profile": profile}
            if client_model is not None:
                options["client_model"] = client_model
            job, _, decision = intake.receive(jobs, "mcp", request, repo, options,
                                               intake_id=intake_id, answers=answers, goal_id=goal_id)
            if decision["gaps"]:
                return intake.questions(job, decision)
            return self.prepare_ready(repo, request, profile, client_identity, job, decision, client_model)

    def prepare_ready(self, repo, request, profile, client_identity, job, decision, client_model=None):
        from .client_identity import opencode_model

        opencode_client = (client_identity or {}).get("client") == "opencode"
        if opencode_client and profile is None:
            profile = "opencode"
        profile, selected = resolve_profile(self.cfg, profile)
        if client_model is not None:
            if not opencode_client or selected["backend"] != "opencode":
                raise ValueError("client_model is only supported for the OpenCode route")
            from .opencode_adapter import _model

            selected["model"] = _model(client_model)
        if opencode_client:
            _check_opencode_route(selected)
        if selected["backend"] == "opencode" and not selected.get("model"):
            selected["model"] = opencode_model(repo, client_identity or {})
        if opencode_client:
            _check_opencode_route(selected)
        authorize_codex(selected, self.root, codex_account_status)
        planner = planner_for(selected, self.cfg, self.root, repo)
        extra = {"job_dir": job, "requirements": decision}
        prepared = prepare_request(repo, request, self.root / ".vanguard" / "jobs", planner,
                                   backend=profile, model=selected.get("model"), worker_backend=selected["backend"],
                                   skills_root=self.root / ".agents/skills", **extra)
        if client_identity is not None:
            save_json(prepared["job_dir"] / "client-identity.json", client_identity)
        from .data_policy import configured_routes, explain_routes

        return {"task_id": prepared["job_dir"].name, "goal_id": decision.get("goal_id"), "status": "planned",
                "repo": str(repo), "profile": profile,
                "client_identity": client_identity,
                "plan": _plan_summary(prepared["plan"]),
                "data_policy": explain_routes(prepared["plan"], configured_routes(self.cfg, profile),
                                              self.cfg.get("data_policy")),
                "plan_path": str(prepared["plan_path"]),
                "lifecycle_path": str(prepared["lifecycle_path"]),
                "next": "Review the spec, task scopes and risk. Then call vanguard_run_task with this task_id."}

    def verify_citations(self, repo_path, revision, citations, claims=None):
        from .citations import verify_citations

        return verify_citations(_git_root(repo_path), revision, citations, claims)

    def explain_policy(self, repo_path, task_id):
        from .contracts import validate
        from .data_policy import configured_routes, explain_routes

        repo = _git_root(repo_path)
        job = job_directory(self.root, task_id)
        lifecycle = _read_json(job / "lifecycle.json")
        if Path(lifecycle["repo"]).resolve() != repo:
            raise ValueError("Task belongs to another project")
        content = (job / "plan.json").read_bytes()
        if hashlib.sha256(content).hexdigest() != lifecycle.get("plan_sha256"):
            raise ValueError("Saved plan changed after preparation")
        plan = validate(json.loads(content))
        return explain_routes(plan, configured_routes(self.cfg, lifecycle.get("backend")),
                              self.cfg.get("data_policy"))

    def revise_task(self, repo_path, task_id, candidate_json, reason, evidence):
        from .plan_revision import prepare_revision

        repo = _git_root(repo_path)
        job = job_directory(self.root, task_id)
        lifecycle = _read_json(job / "lifecycle.json")
        if Path(lifecycle["repo"]).resolve() != repo:
            raise ValueError("Task belongs to another project")
        if not isinstance(candidate_json, str) or len(candidate_json.encode()) > 2 * 1024 * 1024:
            raise ValueError("Candidate JSON must be at most 2 MiB")
        new_job, plan = prepare_revision(job, json.loads(candidate_json), reason, evidence)
        return {"task_id": new_job.name, "parent_task_id": task_id, "status": "planned",
                "plan_path": str(new_job / "plan.json"), "plan": _plan_summary(plan),
                "revision": plan["revision"], "next": "Review the new plan before starting it."}

    def check_client_route(self, task_id, identity, profile=None, *, resume=False):
        if (identity or {}).get("client") != "opencode":
            return
        job = job_directory(self.root, task_id)
        lifecycle = _read_json(job / "lifecycle.json")
        runtime = saved_runtime(self.root / ".vanguard" / "runs" / task_id) if resume else {}
        if resume and not profile and runtime:
            for selected in [runtime.get("selected", {}), *(runtime.get("routes") or {}).values()]:
                _check_opencode_route(selected)
            return
        _, selected = resolve_profile(self.cfg, profile or lifecycle.get("backend"))
        _check_opencode_route(selected)
        if selected.get("backend") == "opencode" and lifecycle.get("model"):
            _check_opencode_route({**selected, "model": lifecycle["model"]})

    def run_for_client(self, task_id, approved, identity):
        self.check_client_route(task_id, identity)
        return self.run_task(task_id, approved)

    def resume_for_client(self, task_id, retry_failed, approved, profile, identity):
        self.check_client_route(task_id, identity, profile, resume=True)
        return self.resume_task(task_id, retry_failed, approved, profile)

    def capabilities(self, profile):
        _, selected = resolve_profile(self.cfg, profile)
        return capability_report(selected)

    def run_task(self, task_id, approved=False):
        job = job_directory(self.root, task_id)
        plan_path = job / "plan.json"
        lifecycle_path = job / "lifecycle.json"
        plan_bytes = plan_path.read_bytes()
        lifecycle = _read_json(lifecycle_path)
        if hashlib.sha256(plan_bytes).hexdigest() != lifecycle.get("plan_sha256"):
            raise ValueError("Saved plan changed after review. Prepare a fresh task.")
        plan = json.loads(plan_bytes.decode("utf-8-sig"))
        if plan.get("execution_allowed") is False:
            raise ValueError("Audit snapshots are read-only and cannot be executed")
        if self.cfg.get("data_policy") is not None:
            from .data_policy import configured_routes, enforce_policy

            enforce_policy(plan, configured_routes(self.cfg, lifecycle.get("backend")), self.cfg["data_policy"])
        approval = gate.evaluate(plan)
        if approval["required"]:
            blocked = self._approval_response(task_id, plan, approved)
            if blocked is not None:
                return blocked
        phase = lifecycle.get("phase")
        if phase not in ("planned",):
            current = self.task_status(task_id)
            coordination = current.get("coordination") or {}
            if (phase == "failed" and current["status"] == "blocked"
                    and coordination.get("status") == "blocked"):
                return self._launch(task_id, ["worker-run", str(job)], mode="requeue")
            if current["status"] == "running":
                return {"task_id": task_id, "status": "running", "run_dir": current.get("run_dir")}
            if current["status"] in ("paused", "failed", "interrupted"):
                return {"task_id": task_id, "status": current["status"],
                        "next": "Use vanguard_resume_task to continue the saved run."}
            raise ValueError(f"Task cannot start from lifecycle phase {phase!r}")
        repo = _git_root(lifecycle["repo"])
        if git(repo, "rev-parse", "HEAD") != lifecycle.get("base_head") or git(repo, "status", "--porcelain"):
            raise ValueError("Project changed after planning. Save/commit the changes and prepare a new task.")
        return self._launch(task_id, ["worker-run", str(job)], mode="run")

    def task_status(self, task_id):
        jobs = self.root / ".vanguard/jobs"
        if isinstance(task_id, str) and JOB_ID_RE.fullmatch(task_id):
            state = intake.load_pending(jobs, jobs / task_id)
            if state and not state.get("completed") and state["route"] in ("mcp", "mcp-research"):
                decision = intake.collect(jobs / task_id, state, interactive=False)
                return {**intake.questions(jobs / task_id, decision), "repo": state["repo"],
                        "route": state["route"], "request": state["request"], "options": state["options"]}
        job = job_directory(self.root, task_id)
        lifecycle = _read_json(job / "lifecycle.json")
        run_dir = self.root / ".vanguard" / "runs" / task_id
        from .job_status import job_status

        status, state, coordination = job_status(job, run_dir, lifecycle)
        identity_path = job / "client-identity.json"
        return {"task_id": task_id, "status": status,
                "repo": lifecycle.get("repo"), "profile": lifecycle.get("backend"),
                "client_identity": _read_json(identity_path) if identity_path.is_file() else None,
                "run_dir": str(run_dir.resolve()) if run_dir.exists() else None,
                "tasks": {key: value.get("status", "unknown")
                          for key, value in state.get("tasks", {}).items()},
                "integration_path": state.get("integration_path"), "coordination": coordination,
                "run_budget_status": budget_diagnostic(run_dir) if state else None,
                "handoffs": handoff_summary(run_dir, state) if state else [],
                "outcomes": {"run_id": task_id, "tool": "vanguard_outcomes"},
                "scorecard": {"run_id": task_id, "tool": "vanguard_scorecard"},
                "plan_path": str((job / "plan.json").resolve())}

    def outcome_report(self, repo_path, run_id):
        return self._run_summary(repo_path, run_id, outcome_summary)

    def scorecard_report(self, repo_path, run_id):
        return self._run_summary(repo_path, run_id, scorecard_summary)

    def release_status_report(self, repo_path, run_id):
        return self._run_summary(repo_path, run_id, release_status)

    def _run_summary(self, repo_path, run_id, summarize):
        repo = _git_root(repo_path)
        if not isinstance(run_id, str) or not JOB_ID_RE.fullmatch(run_id):
            raise ValueError("Invalid run ID")
        run_dir = (self.root / ".vanguard" / "runs" / run_id).resolve()
        runs_root = (self.root / ".vanguard" / "runs").resolve()
        if not run_dir.is_relative_to(runs_root) or not (run_dir / "state.json").is_file():
            raise FileNotFoundError(f"Vanguard run not found: {run_id}")
        state = _read_json(run_dir / "state.json")
        if Path(state.get("repo", "")).resolve() != repo:
            raise ValueError("Vanguard run belongs to another Git project")
        return summarize(run_dir)

    def usage_report(self, repo_path, task_id):
        repo, run_dir = self.project_run(repo_path, task_id)
        report = build_usage_report(run_dir)
        return {"repo": str(repo), "task_id": task_id, **report}

    def trace_report(self, repo_path, task_id):
        from .traces import trace_report

        repo, run_dir = self.project_run(repo_path, task_id)
        report = trace_report(run_dir)
        report.pop("otlp")
        steps = report["steps"]
        return {"repo": str(repo), "task_id": task_id, **report, "steps": steps[-200:],
                "omitted_steps": max(0, len(steps) - 200)}

    def step_reviews(self, repo_path, task_id):
        from .step_review import list_reviews

        repo, run_dir = self.project_run(repo_path, task_id)
        reviews = list_reviews(run_dir)
        return {"repo": str(repo), "task_id": task_id, "reviews": reviews[-100:],
                "omitted": max(0, len(reviews) - 100)}

    def diff_review(self, repo_path, base="HEAD"):
        from .diff_review import review_diff

        report = review_diff(_git_root(repo_path), base)
        findings = report["findings"]
        return {**report, "findings": findings[:200], "omitted_findings": max(0, len(findings) - 200)}

    def provenance_report(self, repo_path, task_id):
        from .provenance import provenance_report

        repo, run_dir = self.project_run(repo_path, task_id)
        return {"repo": str(repo), "task_id": task_id, **provenance_report(run_dir)}

    def budget_report(self, repo_path, task_id):
        from .budget import budget_report

        repo, run_dir = self.project_run(repo_path, task_id)
        return {"repo": str(repo), "task_id": task_id, **budget_report(run_dir)}

    def project_run(self, repo_path, task_id):
        repo = _git_root(repo_path)
        job = job_directory(self.root, task_id)
        lifecycle = _read_json(job / "lifecycle.json")
        try:
            task_repo = Path(lifecycle.get("repo", "")).resolve()
        except (OSError, ValueError):
            raise ValueError("Vanguard task has an invalid project path.") from None
        if task_repo != repo:
            raise ValueError("Vanguard task belongs to another Git project.")
        run_dir = (self.root / ".vanguard" / "runs" / task_id).resolve()
        runs_root = (self.root / ".vanguard" / "runs").resolve()
        if not run_dir.is_relative_to(runs_root) or not (run_dir / "state.json").is_file():
            raise FileNotFoundError(f"Vanguard run not found for task: {task_id}")
        state = _read_json(run_dir / "state.json")
        try:
            run_repo = Path(state.get("repo", "")).resolve()
        except (OSError, ValueError):
            raise ValueError("Vanguard run has an invalid project path.") from None
        if run_repo != repo:
            raise ValueError("Vanguard run belongs to another Git project.")
        return repo, run_dir

    def monitor_status(self, repo_path):
        from .monitor import snapshot

        return snapshot(self.root / ".vanguard" / "runs", _git_root(repo_path))

    def monitor_alerts(self, repo_path):
        from .monitor import alert_states

        return {"alerts": alert_states(self.monitor_status(repo_path))}

    def stop_task(self, repo_path, task_id):
        from .budget import request_stop

        _, directory = self.project_run(repo_path, task_id)
        if _read_json(directory / "state.json").get("status") != "running":
            raise ValueError("Only a running task can be stopped")
        return {"task_id": task_id, "status": "stop_requested", **request_stop(directory)}

    def steer_task(self, repo_path, task_id, worker_task, message):
        from .steering import enqueue

        _, run_dir = self.project_run(repo_path, task_id)
        item = enqueue(run_dir, worker_task, message)
        return {"status": "queued", "id": item["id"], "at": item["at"]}

    def check_log(self, repo_path, task_id, ref, start_line, line_count):
        from .check_logs import read_log

        _, run_dir = self.project_run(repo_path, task_id)
        return read_log(run_dir, ref, start_line, line_count)

    def _approval_response(self, task_id, plan, approved):
        """Ask for chat approval when the derived gate demands a human."""
        if approved:
            return None
        return {"task_id": task_id, "status": "approval_required",
                "risk_review": plan.get("risk_review"), "approval": gate.evaluate(plan),
                "plan": _plan_summary(plan),
                "next": "Show this plan and ask the user before calling vanguard_run_task with approved=true."}

    def resume_task(self, task_id, retry_failed=False, approved=False, profile=None):
        job = job_directory(self.root, task_id)
        lifecycle = _read_json(job / "lifecycle.json")
        plan_bytes = (job / "plan.json").read_bytes()
        if hashlib.sha256(plan_bytes).hexdigest() != lifecycle.get("plan_sha256"):
            raise ValueError("Saved plan changed after review. Prepare a fresh task.")
        plan = json.loads(plan_bytes.decode("utf-8-sig"))
        run_dir = self.root / ".vanguard" / "runs" / task_id
        state_path = run_dir / "state.json"
        if not state_path.is_file():
            return self.run_task(task_id, approved=approved)
        if gate.evaluate(plan)["required"]:
            blocked = self._approval_response(task_id, plan, approved)
            if blocked is not None:
                return blocked
        state = _read_json(state_path)
        status = state.get("status")
        if status == "running":
            current = self.task_status(task_id)
            status = current["status"]
            if status == "running":
                return current
        if status not in ("paused", "failed", "interrupted", "blocked"):
            raise ValueError(f"Run cannot resume from status {status!r}")
        blocker = resume_blocker(run_dir)
        if blocker is not None:
            return {"task_id": task_id, "status": "blocked", "run_dir": str(run_dir),
                    **blocker, "next": blocker["next_action"]}
        require_resume_profile(saved_runtime(run_dir), profile)
        args = ["resume", str(run_dir)]
        if profile:
            resolve_profile(self.cfg, profile)
            args.extend(["--profile", profile])
        if retry_failed:
            args.append("--retry-failed")
        return self._launch(task_id, args, mode="resume")

    def research_init(self, repo_path, slug, question, intake_id=None, answers=None, goal_id=None):
        from .research import validate_workspace_request
        repo = _git_root(repo_path)
        validate_workspace_request(repo, slug, question)
        jobs = self.root / ".vanguard/jobs"
        with intake.resume_lock(jobs, intake_id):
            job, state, decision = intake.receive(jobs, "mcp-research", question, repo, {"slug": slug},
                                                  intake_id=intake_id, answers=answers, goal_id=goal_id)
            if decision["gaps"]:
                return intake.questions(job, decision)
            workspace = init_workspace(repo, slug, question, requirements_spec=decision["spec_block"],
                                       goal_id=decision["goal_id"])
            intake.complete(job, state)
        return {"repo": str(repo), "slug": slug, "workspace": str(workspace["workspace"]),
                "status": "chartered", "question": question.strip(), "goal_id": decision.get("goal_id"),
                "next": "Use the vanguard-research skill to scope the question, collect sources and save checkpoints."}

    def research_status(self, repo_path, slug):
        workspace = _research_workspace(repo_path, slug)
        return research_status(workspace)

    def research_validate(self, repo_path, slug):
        workspace = _research_workspace(repo_path, slug)
        return validate_workspace(workspace)

    def _launch(self, task_id, command, *, mode):
        job = job_directory(self.root, task_id)
        cli_python = Path(sys.executable).absolute()
        config_args = ["--config", str(self.config_file)] if self.config_file else []
        argv = [str(cli_python), "-m", "vanguard.cli", *config_args, *command]
        output_path = job / "worker.log"
        environment = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        creationflags = 0
        options = {"cwd": str(self.root), "env": environment, "stdin": subprocess.DEVNULL,
                   "shell": False, "close_fds": True}
        if os.name == "nt":
            creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            options["creationflags"] = creationflags
        else:
            options["start_new_session"] = True
        with output_path.open("ab") as output:
            options["stdout"] = output
            options["stderr"] = subprocess.STDOUT
            process = self.popen_factory(argv, **options)
        now = datetime.now(timezone.utc).isoformat()
        save_json(job / "worker.json", {"pid": process.pid, "mode": mode, "started_at": now,
                                         "creation_time": process_identity(process.pid),
                                         "log": str(output_path.resolve())})
        lifecycle_path = job / "lifecycle.json"
        lifecycle = _read_json(lifecycle_path)
        lifecycle["phase"] = "running"
        lifecycle["updated_at"] = now
        save_json(lifecycle_path, lifecycle)
        return {"task_id": task_id, "status": "running", "worker_pid": process.pid,
                "run_dir": str((self.root / ".vanguard" / "runs" / task_id).resolve()),
                "next": "Poll vanguard_task_status for a compact checkpoint; full evidence stays on disk."}


def job_directory(root, task_id):
    if not isinstance(task_id, str) or not JOB_ID_RE.fullmatch(task_id):
        raise ValueError("Invalid task ID; pass the 12-character Vanguard task ID returned by prepare_task.")
    root = Path(root).expanduser().resolve()
    job = (root / ".vanguard" / "jobs" / task_id).resolve()
    jobs_root = (root / ".vanguard" / "jobs").resolve()
    if not job.is_relative_to(jobs_root) or not (job / "lifecycle.json").is_file():
        raise FileNotFoundError(f"Vanguard task not found: {task_id}")
    return job


def requires_user_approval(plan):
    """Ask for a human when either the plan's actions or the review demand it."""
    return gate.evaluate(plan)["required"]


def create_server(service=None):
    service = service or VanguardMCPService()
    server = FastMCP(
        "Vanguard Harness",
        instructions=f"Vanguard Harness {__version__}. Use Vanguard for durable, multi-step research "
                     "and software work. Pass the active Git project root and keep the task ID for "
                     "status or resume. When a prepare response reports "
                     f"approval.required=true, ask the user before calling vanguard_run_task. "
                     f"Plan schema {PLAN_SCHEMA}.")
    # The MCP handshake must advertise this package, not the mcp SDK version.
    server._mcp_server.version = __version__

    @server.tool(annotations=READ_ONLY)
    async def vanguard_client_info(ctx: Context) -> str:
        """Report the current MCP client and available provider evidence without contacting a model."""
        return json.dumps(mcp_client_identity(ctx), ensure_ascii=False, indent=2)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False))
    async def vanguard_workflows() -> str:
        """List Vanguard workflows, skills and their available MCP or CLI entry points."""
        return json.dumps(workflow_catalog(), ensure_ascii=False, indent=2)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False))
    async def vanguard_formalize(request: str, kind: Literal["task", "research"] = "task",
                                 answers: dict[str, str] | None = None,
                                 format: Literal["json", "xml"] = "json") -> str:
        """Preview requirements and open questions locally. Preparation still performs its own intake."""
        from .requirements_formalizer import formalize

        if format == "xml":
            from .xml_context import intake_xml

            try:
                decision = await asyncio.to_thread(formalize, request, kind=kind, answers=answers)
                return intake_xml(decision)
            except (TypeError, ValueError) as error:
                return json.dumps({"error": type(error).__name__, "message": str(error)}, ensure_ascii=False)
        return await _async_json_result(lambda: formalize(request, kind=kind, answers=answers))

    @server.tool(annotations=WRITES)
    async def vanguard_goal_start(repo_path: str, request: str) -> str:
        """Save a goal for a new request before routing. Pass its ID to prepare_task."""
        from .goals import GoalStore
        from .requirements_formalizer import formalize

        def start_goal():
            repo = Path(repo_path).expanduser().resolve()
            if not repo.is_dir():
                raise ValueError("Goal project must be an existing directory")
            decision = formalize(request)
            return GoalStore(service.root / ".vanguard/goals").create(repo, decision["objective"])

        return await _async_json_result(start_goal)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_goal_show(repo_path: str, goal_id: str) -> str:
        """Read a saved goal and its history for this project."""
        from .goals import GoalStore

        return await _async_json_result(GoalStore(service.root / ".vanguard/goals").get, goal_id, repo_path)

    @server.tool(annotations=WRITES)
    async def vanguard_goal_report(repo_path: str, goal_id: str, status: str,
                                   success_criteria: list[str], evidence: str) -> str:
        """Report client-verified work without a controller run. Controller goals use run checks."""
        from .goals import GoalStore

        return await _async_json_result(GoalStore(service.root / ".vanguard/goals").report,
                                        goal_id, repo_path, status, success_criteria, evidence)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                            idempotentHint=False, openWorldHint=False))
    async def vanguard_document_render(repo_path: str, input_path: str, output_stem: str,
                                       formats: list[Literal["md", "tex", "pdf", "docx"]],
                                       font_path: str | None = None) -> str:
        """Render a selected project JSON document locally without fetching or overwriting files."""
        from .documents import generate_project_document

        return await _async_json_result(generate_project_document, repo_path, input_path, output_stem,
                                        formats, font_path)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False))
    async def vanguard_analyze_project(repo_path: str) -> str:
        """Run Vanguard AI Analyzer on a local project and return its bounded static evidence report."""
        return await _async_json_result(analyze_project, repo_path)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_project_status(repo_path: str) -> str:
        """Read the selected Git project's branch, HEAD and working-tree cleanliness."""
        return await _async_json_result(service.project_status, repo_path)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_list_tasks(repo_path: str, limit: int = 20) -> str:
        """List recent saved Vanguard tasks for one Git project."""
        return await _async_json_result(service.list_tasks, repo_path, limit)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_project_view(repo_path: str) -> str:
        """Read shared project run cards, task dependencies and active leases."""
        return await _async_json_result(service.project_view, repo_path)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_project_events(repo_path: str, cursor: str | None = None, limit: int = 50) -> str:
        """Read bounded project events; pass the returned cursor to reconnect."""
        return await _async_json_result(service.project_events, repo_path, cursor, limit)

    @server.tool(annotations=WRITES)
    async def vanguard_project_integrate(repo_path: str, run_ids: list[str], timeout: int = 120) -> str:
        """Verify completed runs together in a new local worktree; never modifies the user checkout."""
        return await _async_json_result(service.project_integrate, repo_path, run_ids, timeout)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_coordination_status(repo_path: str) -> str:
        """Read active path leases and owners for one Git project."""
        return await _async_json_result(service.coordination_status, repo_path)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_monitor_alerts(repo_path: str) -> str:
        """Read current local warnings for stalled workers and decisions."""
        return await _async_json_result(service.monitor_alerts, repo_path)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_monitor_status(repo_path: str) -> str:
        """Read a project-scoped snapshot of saved run and worker statuses."""
        return await _async_json_result(service.monitor_status, repo_path)

    @server.tool(annotations=WRITES)
    async def vanguard_stop_task(repo_path: str, task_id: str) -> str:
        """Request a stop for this project's running task, preserving its worktree."""
        return await _async_json_result(service.stop_task, repo_path, task_id)

    @server.tool(annotations=WRITES)
    async def vanguard_steer_task(repo_path: str, task_id: str, worker_task: str, message: str) -> str:
        """Queue a user clarification for a running built-in worker. External CLI workers cannot be steered."""
        return await _async_json_result(service.steer_task, repo_path, task_id, worker_task, message)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_check_log(repo_path: str, task_id: str, ref: str,
                                 start_line: int = 1, line_count: int = 120) -> str:
        """Read a bounded window of a redacted check log for this project run."""
        return await _async_json_result(service.check_log, repo_path, task_id, ref, start_line, line_count)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_sessions_list(repo_path: str, client: str, all_projects: bool = False,
                                    limit: int = 20) -> str:
        """List local session metadata; all_projects broadens metadata only."""
        return await _async_history_json_result(service.sessions_list, repo_path, client, all_projects, limit)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_sessions_show(repo_path: str, client: str, session_id: str) -> str:
        """Show a bounded, redacted excerpt from one explicitly selected prior session."""
        return await _async_history_json_result(service.sessions_show, repo_path, client, session_id)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_sessions_search(repo_path: str, query: str, client: str = "all",
                                       content: bool = False, all_projects: bool = False,
                                       limit: int = 20) -> str:
        """Search bounded metadata, or explicitly selected current-project content; never persists an index."""
        return await _async_history_json_result(service.sessions_search, repo_path, query,
                                                client, content, all_projects, limit)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_sessions_handoff(repo_path: str, client: str, session_id: str,
                                       target_task: str) -> str:
        """Preview a local handoff for an exact prior session; no prompt or source is changed."""
        return await _async_history_json_result(service.sessions_handoff, repo_path, client,
                                                session_id, target_task)

    @server.tool(annotations=WRITES)
    async def vanguard_prepare_task(ctx: Context, repo_path: str, request: str, profile: str | None = None,
                                    intake_id: str | None = None, answers: dict[str, str] | None = None,
                                    client_model: str | None = None, mode: str = "write",
                                    goal_id: str | None = None) -> str:
        """Ask open requirements before planning. Repeat original arguments with intake_id and answers by gap ID."""
        return await _async_json_result(service.prepare_task, repo_path, request, profile, mcp_client_identity(ctx),
                                        intake_id, answers, client_model, mode, goal_id)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                            idempotentHint=False, openWorldHint=True))
    async def vanguard_build_prepare(ctx: Context, repo_path: str, request: str, profile: str | None = None,
                                     intake_id: str | None = None, answers: dict[str, str] | None = None,
                                     client_model: str | None = None, goal_id: str | None = None) -> str:
        """Prepare an explicit Vanguard Build request using normal intake and approval gates. Does not run it."""
        return await _async_json_result(service.prepare_task, repo_path, request, profile, mcp_client_identity(ctx),
                                        intake_id, answers, client_model, "write", goal_id)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_verify_citations(repo_path: str, revision: str, citations: list[dict],
                                        claims: list[dict] | None = None) -> str:
        """Check line ranges and optional hashes against a Git commit; meaning needs review."""
        return await _async_json_result(service.verify_citations, repo_path, revision, citations, claims)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_explain_policy(repo_path: str, task_id: str) -> str:
        """Explain configured worker data boundaries for a saved plan without contacting providers."""
        return await _async_json_result(service.explain_policy, repo_path, task_id)

    @server.tool(annotations=WRITES)
    async def vanguard_revise_task(repo_path: str, task_id: str, candidate_json: str,
                                   reason: str, evidence: list[str]) -> str:
        """Save a new review-required plan without changing or starting the parent run."""
        return await _async_json_result(service.revise_task, repo_path, task_id, candidate_json, reason, evidence)

    @server.tool(annotations=WRITES)
    async def vanguard_run_task(ctx: Context, task_id: str, approved: bool = False) -> str:
        """Run a saved plan as a detached job; high-risk plans need explicit user approval first."""
        return await _async_json_result(service.run_for_client, task_id, approved, mcp_client_identity(ctx))

    @server.tool(annotations=READ_ONLY)
    async def vanguard_task_status(task_id: str) -> str:
        """Read a compact task/checkpoint summary without loading the full run log."""
        return await _async_json_result(service.task_status, task_id)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_step_reviews(repo_path: str, task_id: str) -> str:
        """Read local reviewer comments bound to recorded dispatch steps."""
        return await _async_json_result(service.step_reviews, repo_path, task_id)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_budget_report(repo_path: str, task_id: str) -> str:
        """Read observed run and role spending limits for a saved run."""
        return await _async_json_result(service.budget_report, repo_path, task_id)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_provenance_report(repo_path: str, task_id: str) -> str:
        """Read configured and provider-reported model metadata for a saved run."""
        return await _async_json_result(service.provenance_report, repo_path, task_id)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_diff_review(repo_path: str, base: str = "HEAD") -> str:
        """Inspect changed lines for advisory risk patterns without returning source text."""
        return await _async_json_result(service.diff_review, repo_path, base)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_trace_report(repo_path: str, task_id: str) -> str:
        """Read local dispatch costs and timings coverage without sending telemetry."""
        return await _async_json_result(service.trace_report, repo_path, task_id)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_usage_report(repo_path: str, task_id: str) -> str:
        """Read saved usage counters for one project run; Codex counters are not a subscription meter."""
        return await _async_json_result(service.usage_report, repo_path, task_id)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_outcomes(repo_path: str, run_id: str) -> str:
        """Show controller-verified outcomes for one run in the selected Git project."""
        return await _async_json_result(service.outcome_report, repo_path, run_id)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_scorecard(repo_path: str, run_id: str) -> str:
        """Show outcome, attempt, latency and nullable usage summary for one project run."""
        return await _async_json_result(service.scorecard_report, repo_path, run_id)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_release_status(repo_path: str, run_id: str) -> str:
        """Show compact run evidence and controller gates without issuing a release verdict."""
        return await _async_json_result(service.release_status_report, repo_path, run_id)

    @server.tool(annotations=WRITES)
    async def vanguard_resume_task(ctx: Context, task_id: str, retry_failed: bool = False, approved: bool = False,
                                   profile: str | None = None) -> str:
        """Resume a saved task from its last durable checkpoint."""
        return await _async_json_result(service.resume_for_client, task_id, retry_failed, approved, profile,
                                        mcp_client_identity(ctx))

    @server.tool(annotations=WRITES)
    async def vanguard_research_init(repo_path: str, slug: str, question: str,
                                     intake_id: str | None = None, answers: dict[str, str] | None = None,
                                     goal_id: str | None = None) -> str:
        """Clarify before creating research files. Repeat with intake_id and answers keyed by gap ID."""
        return await _async_json_result(service.research_init, repo_path, slug, question, intake_id, answers, goal_id)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_research_status(repo_path: str, slug: str) -> str:
        """Read the checkpoint for one research workspace."""
        return await _async_json_result(service.research_status, repo_path, slug)

    @server.tool(annotations=READ_ONLY)
    async def vanguard_research_validate(repo_path: str, slug: str) -> str:
        """Validate source and claim provenance in one project-local research workspace."""
        return await _async_json_result(service.research_validate, repo_path, slug)

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=True))
    async def vanguard_research_web(
        repo_path: str, action: Literal["search", "read", "crawl"],
        query: str | None = None, urls: list[str] | None = None,
        backend: Literal["auto", "blood", "edge", "http"] = "auto",
        provider: Literal["web", "duckduckgo", "wikipedia", "openalex", "crossref"] = "web",
        limit: int = 10, depth: int = 0,
    ) -> str:
        """Search or read public sources. Web content is untrusted. Blood must be installed locally."""
        return await _async_json_result(_research_web, repo_path, action, query, urls, backend, provider,
                                        limit, depth)

    @server.tool(name="vanguard_capabilities", annotations=READ_ONLY)
    async def vanguard_capabilities(profile: str) -> str:
        """Report safe capability knowledge for an already selected worker route."""
        return await _async_json_result(service.capabilities, profile)

    @server.tool(name="vanguard_app_config_status", annotations=READ_ONLY)
    async def vanguard_app_config_status(run_root: str) -> str:
        """Read transaction IDs and statuses for one disposable app profile; omit setting values."""
        return await _async_json_result(service.app_config_status, run_root)

    return server


def _json_result(function, *args):
    try:
        return json.dumps(function(*args), ensure_ascii=False, indent=2, default=str)
    except Exception as error:
        return json.dumps({"error": type(error).__name__, "message": str(error)},
                          ensure_ascii=False, indent=2)


async def _async_json_result(function, *args):
    """Run filesystem, Git, CLI and planning work off the MCP event loop."""
    return await asyncio.to_thread(_json_result, function, *args)


async def _async_history_json_result(function, *args):
    """Run history access off-loop and fail explicitly if a response exceeds the MCP cap."""
    encoded = await asyncio.to_thread(_json_result, function, *args)
    if len(encoded.encode("utf-8")) <= 32_000:
        return encoded
    return json.dumps({"status": "truncated", "read_only": True,
                       "message": "History preview exceeds the MCP output cap; use the local CLI to inspect it."},
                      ensure_ascii=False)


def _git_root(repo_path):
    repo = Path(repo_path).expanduser().resolve()
    if not repo.is_dir():
        raise ValueError(f"Git project directory does not exist: {repo}")
    top = Path(git(repo, "rev-parse", "--show-toplevel")).resolve()
    if not top.is_dir():
        raise ValueError(f"Could not resolve Git project root: {repo}")
    return top


def _research_web(repo_path, action, query, urls, backend, provider, limit, depth):
    from . import research_web

    repo = _git_root(repo_path)
    if action == "search":
        return {"results": research_web.search(repo, query or "", backend, provider, limit)}
    if action == "read":
        if not urls or len(urls) != 1:
            raise ValueError("Read requires exactly one URL")
        return research_web.compact_page(research_web.read_page(repo, urls[0], backend), 16000)
    result = research_web.crawl(repo, urls or [], backend, limit, depth)
    return research_web.compact_crawl(result)


def _research_workspace(repo_path, slug):
    repo = _git_root(repo_path)
    if not isinstance(slug, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+){0,7}", slug):
        raise ValueError("Research slug must be lowercase words separated by single hyphens.")
    workspace = (repo / "research" / slug).resolve()
    if not workspace.is_relative_to(repo / "research") or not workspace.is_dir():
        raise FileNotFoundError(f"Research workspace not found: {slug}")
    state = _read_json(workspace / "state.json")
    stored_repo = state.get("repo")
    if not isinstance(stored_repo, str) or not stored_repo.strip():
        raise ValueError("Research workspace belongs to another Git project.")
    stored_repo_path = Path(stored_repo)
    if not stored_repo_path.is_absolute():
        stored_repo_path = repo / stored_repo_path
    if stored_repo_path.resolve() != repo:
        raise ValueError("Research workspace belongs to another Git project.")
    return workspace


def _read_json(path):
    return json.loads(read_text(path, encoding="utf-8-sig"))


def _plan_summary(plan):
    return {"name": plan.get("name", ""), "goal": plan.get("goal"),
            "spec": plan.get("spec", "")[:8_000],
            "prototype": plan.get("prototype"), "risk_review": plan.get("risk_review"),
            "revision": plan.get("revision"),
            "approval": gate.evaluate(plan),
            "tasks": [{"id": task["id"], "title": task["title"], "role": task.get("role", "implementer"),
                       "depends_on": task.get("depends_on", []), "paths": task["paths"],
                       "risk_review": task.get("risk_review"),
                       "checks": task["checks"]} for task in plan.get("tasks", [])],
            "integration_checks": plan.get("integration_checks", [])}


def main():
    create_server().run()


if __name__ == "__main__":
    main()
