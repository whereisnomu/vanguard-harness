"""Small CLI: configuration, model planning, execution, evidence and memory."""

import argparse
import hashlib
import importlib.metadata
import json
import os
import shutil
import sys
import tomllib
import uuid
from pathlib import Path

from .agents import (ChatClient, CodexClient, CodexWorker, HermesClient, HermesWorker, LocalWorker,
                     hermes_config_preflight, make_plan, read_bounded)
from .contracts import load
from .evaluation_replay import SAFE_CHECKS, replay as replay_evidence, summary as evidence_summary
from .memory import Memory
from .learning import project_learning_dir, refresh_project_learning, review_learning
from .process import git, run
from .profiles import (authorize_codex, claude_key_env, claude_transport, configured_claude_route,
                       require_resume_profile, resolve_profile, saved_runtime, saved_selection)
from .research import checkpoint as research_checkpoint
from .research import init_knowledge_base, init_workspace, propose_kb, status as research_status
from .research import validate_workspace as validate_research_workspace
from .runner import Orchestrator, save_json

ROOT = Path(__file__).resolve().parents[2]


def config(args):
    path = Path(args.config).resolve() if args.config else ROOT / "harness.toml"
    return tomllib.loads(path.read_text(encoding="utf-8")), path.parent


def profile(args, cfg):
    _, result = resolve_profile(cfg, args.profile)
    for field in ("base_url", "model", "key_env"):
        if getattr(args, field, None):
            result[field] = getattr(args, field)
    return configured_claude_route(result) if result["backend"] == "claude" else result


def client_for(p, cfg):
    return ChatClient(base_url=p.get("base_url", "http://127.0.0.1:1234/v1"), model=p.get("model"),
                      key_env=p.get("key_env", "LM_STUDIO_API_TOKEN"),
                      timeout=cfg.get("api_timeout", 120), max_tokens=cfg.get("max_tokens", 3072))


def planner_for(selected, cfg, root, cwd):
    if selected["backend"] == "claude":
        from .claude import ClaudeClient

        route = claude_transport(selected)
        return ClaudeClient(cwd, route.key_env, selected.get("model"),
                            selected.get("worker_timeout", 300), transport=route)
    if selected["backend"] != "codex":
        if selected["backend"] == "hermes":
            executable = selected.get("executable", "hermes")
            if "/" in executable or "\\" in executable:
                executable = str((root / executable).resolve())
            elif not shutil.which(executable):
                raise ValueError(f"Hermes CLI is not on PATH: {executable}")
            home = selected.get("home", ".tools/hermes-home")
            home = str((root / home).resolve()) if not Path(home).is_absolute() else home
            return HermesClient(executable, home, cwd, selected.get("model"),
                                selected.get("worker_timeout", 300), selected.get("provider"))
        return client_for(selected, cfg)
    executable = selected.get("executable", "codex")
    if "/" in executable or "\\" in executable:
        executable = str((root / executable).resolve())
    elif not shutil.which(executable):
        raise ValueError(f"Codex CLI is not on PATH: {executable}")
    return CodexClient(executable, cwd, selected.get("model"), selected.get("worker_timeout", 300),
                       selected.get("windows_sandbox"))


def worker_for(selected, cfg, root, max_turns=None, max_sessions=None, context_tokens=None):
    backend = selected["backend"]
    if backend == "claude":
        from .claude import ClaudeWorker

        route = claude_transport(selected)
        return ClaudeWorker(route.key_env, selected.get("model"),
                            selected.get("worker_timeout", 900), transport=route)
    if backend == "hermes":
        exe = (root / selected["executable"]).resolve()
        if not exe.exists():
            raise ValueError(f"Hermes is not installed at {exe}")
        return HermesWorker(exe, root / selected["home"], selected.get("model"),
                            selected.get("worker_timeout", 900), selected.get("provider"))
    if backend == "codex":
        executable = selected.get("executable", "codex")
        if "/" in executable or "\\" in executable:
            executable = str((root / executable).resolve())
        return CodexWorker(executable, selected.get("model"),
                           selected.get("worker_timeout", 900), selected.get("windows_sandbox"))
    continuation = cfg.get("continuation", {})
    return LocalWorker(client_for(selected, cfg),
                       max_turns=max_turns if max_turns is not None else cfg.get("max_turns", 24),
                       max_sessions=max_sessions if max_sessions is not None else continuation.get("max_sessions", 8),
                       context_tokens=context_tokens if context_tokens is not None else continuation.get("context_tokens"))


def usage_report(directory):
    state = json.loads((Path(directory) / "state.json").read_text(encoding="utf-8"))
    usages = []
    codex_traces = {tid: [] for tid in state["tasks"]}
    tasks = {}
    for tid, record in state["tasks"].items():
        worker = record.get("worker", {})
        calls = worker.get("usage_by_call", [])
        tasks[tid] = {"status": record["status"], "backend": worker.get("backend"),
                      "model": worker.get("model"), "seconds": worker.get("seconds"),
                      "calls": len(calls) if calls else None}
    evidence = Path(directory) / "evidence"
    for trace in evidence.glob("agent-*.json"):
        data = json.loads(trace.read_text(encoding="utf-8"))
        usages.extend(data.get("usage_by_call", []))
    codex_runs = 0
    codex_turns = []
    for trace in evidence.glob("codex-*.json"):
        name = trace.stem.removeprefix("codex-")
        task_id, separator, attempt = name.rpartition("-")
        if not separator or not attempt.isdigit() or task_id not in codex_traces:
            continue
        try:
            data = json.loads(trace.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict) or not isinstance(data.get("output"), str):
            continue
        codex_runs += 1
        turns = []
        for line in data.get("output", "").splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(event, dict) and event.get("type") == "turn.completed" \
                    and isinstance(event.get("usage"), dict):
                turns.append(event["usage"])
        codex_traces[task_id].extend(turns)
        codex_turns.extend(turns)
    for tid, turns in codex_traces.items():
        if tasks[tid]["backend"] == "codex":
            tasks[tid]["codex_cli_usage"] = {
                "reported_model_turns": len(turns) if turns else None,
                **_codex_token_totals(turns),
            }
    totals = {}
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        values = [u[key] for u in usages if isinstance(u.get(key), int)]
        totals[key] = sum(values) if values else None
    codex_usage = {"worker_runs": codex_runs, "reported_model_turns": len(codex_turns),
                   **_codex_token_totals(codex_turns)}
    report = {"status": state["status"], "tasks": tasks, "tokens_reported_by_api": totals,
            "recorded_api_calls": len(usages),
            "codex_cli_usage": codex_usage,
            "note": "Missing usage is unknown, not zero. Saved failed attempts are included; requests "
                    "without a returned usage record remain unknown. Codex CLI counters are reported by "
                    "the CLI and are not a ChatGPT Plus quota meter. "
                    "Token counts are not subscription limits or monetary cost."}
    if "dispatch_journal_version" in state:
        from .dispatch_evidence import cost_report
        report["dispatch_cost"] = cost_report(directory, state)
    claude_runs = {}
    for task_id, _, usage in _claude_attempts(evidence, tasks):
        claude_runs.setdefault(task_id, []).append(usage)
    if claude_runs:
        for task_id, calls in claude_runs.items():
            tasks[task_id]["claude_sdk_usage"] = _claude_usage_totals(calls)
        report["claude_sdk_usage"] = _claude_usage_totals(
            [call for calls in claude_runs.values() for call in calls])
    return report


def _claude_attempts(evidence, task_ids):
    for path in evidence.glob("*-*.json"):
        task_id, _, attempt = path.stem.rpartition("-")
        if task_id not in task_ids or not attempt.isascii() or not attempt.isdigit() or path.is_symlink():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        worker = data.get("worker") if isinstance(data, dict) else None
        if isinstance(worker, dict) and worker.get("backend") == "claude":
            usage = worker.get("usage")
            yield task_id, int(attempt), usage if isinstance(usage, dict) else {}


def _claude_usage_totals(calls):
    totals = {"worker_runs": len(calls)}
    for key in ("input_tokens", "output_tokens", "cached_input_tokens",
                "cache_creation_input_tokens", "estimated_cost_usd"):
        types = (int, float) if key == "estimated_cost_usd" else (int,)
        values = [call.get(key) for call in calls]
        totals[key] = (sum(values) if all(type(value) in types and 0 <= value <= 2**53 - 1
                                          for value in values) else None)
    return totals


def _codex_token_totals(turns):
    totals = {}
    for key in ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens"):
        values = [turn.get(key) for turn in turns]
        totals[key] = (sum(values) if values and all(type(value) is int and value >= 0 for value in values)
                       else None)
    totals["total_tokens"] = (
        totals["input_tokens"] + totals["output_tokens"]
        if totals["input_tokens"] is not None and totals["output_tokens"] is not None else None
    )
    return totals


def installed(name):
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _claude_diagnostics(cfg):
    profiles = {}
    # Enumerate names without retrieving the credential value, including an empty value.
    names = set(os.environ)
    for profile_name, selected in cfg.get("profiles", {}).items():
        if selected.get("backend") != "claude":
            continue
        try:
            name = claude_key_env(selected)
        except ValueError:
            profiles[profile_name] = {"key_env": None, "key_env_present": None,
                                      "error": "Invalid environment variable name."}
            continue
        lookup_name = name.upper() if os.name == "nt" else name
        profiles[profile_name] = {"key_env": name, "key_env_present": lookup_name in names}
    return {"version": installed("claude-agent-sdk"), "profiles": profiles}


def doctor(cfg, root):
    p = cfg.get("profiles", {}).get("lmstudio", {})
    client = client_for(p, {**cfg, "api_timeout": 3})
    try:
        api = {"reachable": True, "models": client.models()}
    except Exception as exc:
        api = {"reachable": False, "reason": str(exc)}
    hermes_profile = cfg["profiles"]["hermes"]
    hermes = root / hermes_profile["executable"]
    hermes_home = Path(hermes_profile.get("home", ".tools/hermes-home"))
    if not hermes_home.is_absolute():
        hermes_home = root / hermes_home
    hermes_cli = {"reachable": False, "reason": "Hermes executable is not installed"}
    if hermes.exists():
        # Version probing must not load the project provider/auth configuration or start inference.
        result = run([str(hermes), "--version"], root, 5)
        hermes_cli = {"reachable": result["code"] == 0, "code": result["code"],
                      "version": result["output"].strip()[-500:]}
    ouroboros = root / ".tools/ouroboros-env/Scripts/ooo.exe"
    return {"python": sys.version.split()[0], "harness": installed("vanguard-harness"),
            "git": shutil.which("git"), "uv": shutil.which("uv"), "model_api": api,
            "hermes_installed": hermes.exists(), "hermes_executable": str(hermes),
            "hermes": {"cli": hermes_cli, "home": str(hermes_home),
                       "provider": hermes_profile.get("provider"),
                       "preflight": hermes_config_preflight(
                           hermes, hermes_home, root, hermes_profile.get("provider"),
                           hermes_profile.get("model")),
                       "auth": "not probed; authenticate Hermes explicitly"},
            "ouroboros_installed": ouroboros.exists(), "honcho_sdk": installed("honcho-ai"),
            "claude_sdk": _claude_diagnostics(cfg),
            "honcho_key_configured": bool(os.environ.get(cfg.get("memory", {}).get("honcho_key_env", ""))),
            "project_skills": sorted(p.parent.name for p in (root / ".agents/skills").glob("*/SKILL.md")),
            "memory_backend": cfg.get("memory", {}).get("backend", "sqlite")}


def honcho_sync(cfg, export_file, session_id):
    """Send only a separately exported, reviewable local memory file."""
    from honcho import Honcho
    m = cfg["memory"]
    key = os.environ.get(m["honcho_key_env"])
    if not key and m["honcho_base_url"].startswith("https://"):
        raise ValueError(f"Set {m['honcho_key_env']} for the configured Honcho server")
    rows = json.loads(read_bounded(export_file, 1024 * 1024))
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a nonempty memory export JSON array")
    if any(not isinstance(row, dict) or not isinstance(row.get("project"), str)
           or not row["project"] or not isinstance(row.get("content"), str) for row in rows):
        raise ValueError("Memory export must contain project-scoped text records")
    projects = {row["project"] for row in rows}
    if len(projects) != 1:
        raise ValueError("One Honcho sync must contain exactly one project")
    suffix = hashlib.sha256(next(iter(projects)).encode()).hexdigest()[:12]
    workspace = m["honcho_workspace"] + "-" + suffix
    # One peer and one caller-named session make the project boundary explicit.
    client = Honcho(api_key=key, base_url=m["honcho_base_url"], workspace_id=workspace,
                    timeout=20, max_retries=0)
    peer = client.peer("vanguard")
    session = client.session(session_id)
    session.add_messages([peer.message(str(row["content"])) for row in rows])
    return {"sent": len(rows), "workspace": workspace, "session": session_id}


def parser():
    p = argparse.ArgumentParser(description="Vanguard: specification -> task DAG -> checked integration")
    p.add_argument("--config", help="Path to harness.toml")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="Inspect installed tools and the local API; no inference")
    sub.add_parser("models", help="List models exposed by the selected API")
    sub.add_parser("start", help="Open the interactive local-agent launcher")
    connect = sub.add_parser("connect", help="Connect a chat client to the persistent Vanguard MCP server")
    connect_sub = connect.add_subparsers(dest="client", required=True)
    connect_sub.add_parser("codex", help="Connect Codex CLI/Desktop and install the Vanguard skill")
    connect_sub.add_parser("opencode", help="Connect OpenCode and install the Vanguard skill")
    worker = sub.add_parser("worker-run", help=argparse.SUPPRESS)
    worker.add_argument("job_dir")
    v = sub.add_parser("validate", help="Validate a task plan without executing commands")
    v.add_argument("plan")
    plan = sub.add_parser("plan", help="Draft and validate a JSON plan; does not execute it")
    plan.add_argument("--request-file", required=True)
    plan.add_argument("--repo", required=True)
    plan.add_argument("--out", required=True)
    for name in ("run", "resume"):
        r = sub.add_parser(name, help="Execute an explicit plan" if name == "run" else "Resume a saved run")
        if name == "run":
            r.add_argument("plan")
            r.add_argument("--repo", required=True)
            r.add_argument("--run-dir")
            r.add_argument("--base-head", help="Expected planning HEAD; checked again after coordination wait")
        else:
            r.add_argument("run_dir")
            r.add_argument("--retry-failed", action="store_true", help="Retry failed tasks in new worktrees")
        r.add_argument("--workers", type=int)
        r.add_argument("--max-turns", type=int)
        r.add_argument("--max-sessions", type=int, help="Fresh contexts per invocation; then pause durably")
        r.add_argument("--context-tokens", type=int, help="Cap context budget; LM Studio loaded limit also applies")
        r.add_argument("--progress", action="store_true", help="Print task/tool/context progress to stderr")
    s = sub.add_parser("status")
    s.add_argument("run_dir")
    evidence = sub.add_parser("evidence", help="Show metadata-only evaluation evidence for a run")
    evidence.add_argument("run_dir")
    evidence.add_argument("--task")
    evidence.add_argument("--attempt", type=int)
    replay = sub.add_parser("evidence-replay", help="Run one safe, read-only diagnostic check")
    replay.add_argument("run_dir")
    replay.add_argument("check", choices=SAFE_CHECKS)
    u = sub.add_parser("usage", help="Summarize observed worker calls and API usage; no model call")
    u.add_argument("run_dir")
    reconcile_parser = sub.add_parser("reconcile", help="Inspect saved run evidence without resuming")
    reconcile_parser.add_argument("run_dir")
    m = sub.add_parser("memory")
    m.add_argument("--repo")
    m.add_argument("--query", default="")
    m.add_argument("--export")
    memory_sub = m.add_subparsers(dest="memory_command")
    for action in ("status", "flush", "retry", "migrate"):
        operation = memory_sub.add_parser(action)
        operation.add_argument("--repo", default=argparse.SUPPRESS)
        if action in ("flush", "migrate"):
            operation.add_argument("--dry-run", action="store_true")
        if action == "migrate":
            operation.add_argument("--from-export", required=True)
    learn = sub.add_parser("learn", help="Review evidence-backed learning across this project's runs")
    learn_sub = learn.add_subparsers(dest="learn_command", required=True)
    learn_status = learn_sub.add_parser("status", help="Refresh and show automatic run-quality observations")
    learn_status.add_argument("--repo", required=True)
    learn_status.add_argument("--runs-root", help="Defaults to this Vanguard installation's run directory")
    learn_review = learn_sub.add_parser("review", help="Approve or reject one repeated-signal lesson")
    learn_review.add_argument("--repo", required=True)
    learn_review.add_argument("--proposal", required=True)
    learn_review.add_argument("--decision", choices=("approve", "reject"), required=True)
    h = sub.add_parser("honcho-sync", help="Upload an explicit memory export to Honcho")
    h.add_argument("export_file")
    h.add_argument("--session", required=True)
    research = sub.add_parser("research", help="Create and maintain durable research workspaces")
    research_sub = research.add_subparsers(dest="research_command", required=True)
    research_init = research_sub.add_parser("init", help="Create a project-local research workspace")
    research_init.add_argument("--repo", required=True)
    research_init.add_argument("--slug", required=True)
    research_init.add_argument("--question", required=True)
    research_state = research_sub.add_parser("status", help="Show a research workspace checkpoint")
    research_state.add_argument("--workspace", required=True)
    research_validate = research_sub.add_parser("validate", help="Validate source and claim provenance")
    research_validate.add_argument("--workspace", required=True)
    research_save = research_sub.add_parser("checkpoint", help="Save the next durable research handoff")
    research_save.add_argument("--workspace", required=True)
    research_save.add_argument("--done", required=True)
    research_save.add_argument("--next-action", required=True)
    research_save.add_argument("--phase", choices=("chartered", "searching", "extracting", "synthesizing",
                                                    "review", "paused", "accepted", "stale", "failed"))
    research_save.add_argument("--open-question", action="append", default=[])
    research_propose = research_sub.add_parser("propose-kb", help="Create a review-only shared KB proposal")
    research_propose.add_argument("--workspace", required=True)
    research_propose.add_argument("--kb-root")
    research_kb = research_sub.add_parser("kb-init", help="Initialize the separate shared knowledge-base Git repo")
    research_kb.add_argument("--path")
    anything = sub.add_parser("anything", help="Discover and use project-scoped CLI-Anything tools")
    anything.add_argument("--repo", default=".", help="Git project (defaults to the current directory)")
    anything.add_argument("--approve", action="store_true",
                          help="Confirm a planned CLI-Hub install, update, removal or app launch")
    anything.add_argument("hub_args", nargs=argparse.REMAINDER,
                          help="CLI-Hub command: setup, doctor, list, search, info, install, ...")
    for command in ("models", "plan", "run", "resume"):
        cmd = sub.choices[command]
        cmd.add_argument("--profile")
        cmd.add_argument("--base-url")
        cmd.add_argument("--model")
        cmd.add_argument("--key-env")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        command = args.command
        if command == "reconcile":
            from .reconciliation import reconcile

            result = reconcile(args.run_dir)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return {"safe_to_continue": 0, "human_review": 1, "blocked": 2}[result["decision"]]
        cfg, root = config(args)
        if command == "doctor":
            result = doctor(cfg, root)
        elif command == "start":
            from .launcher import menu
            return menu(cfg, root, config_file=args.config)
        elif command == "connect":
            from .client_setup import connect_codex, connect_opencode
            result = (connect_codex(root) if args.client == "codex" else connect_opencode(root))
        elif command == "worker-run":
            from .launcher import execute_prepared_plan
            job_dir = Path(args.job_dir).expanduser().resolve()
            lifecycle = json.loads((job_dir / "lifecycle.json").read_text(encoding="utf-8"))
            if not lifecycle.get("backend"):
                raise ValueError("Saved plan has no worker profile. Prepare it again with an explicit profile.")
            config_file = Path(args.config).resolve() if args.config else root / "harness.toml"
            result = execute_prepared_plan(job_dir, lifecycle["backend"], lifecycle.get("model"),
                                           config_file=config_file, runner=main)
            print(json.dumps({"status": result["status"], "run_dir": str(result["run_dir"]),
                              "integration_path": str(result["integration_path"])
                              if result["integration_path"] else None}, ensure_ascii=False, indent=2))
            return result["exit_code"]
        elif command == "validate":
            plan = load(args.plan)
            result = {"valid": True, "name": plan["name"], "tasks": len(plan["tasks"])}
        elif command == "models":
            selected = profile(args, cfg)
            if selected["backend"] == "claude":
                from .fcc_models import list_fcc_models

                result = list_fcc_models(selected)
            elif selected["backend"] == "local":
                result = client_for(selected, cfg).models()
            else:
                raise ValueError("Model listing requires --profile lmstudio or an FCC profile.")
        elif command == "plan":
            if Path(args.out).exists():
                raise ValueError("Output plan already exists; choose a new path")
            files = git(args.repo, "ls-files").splitlines()
            from .agents import private
            from .launcher import codex_account_status

            files = [f for f in files if not private(f)]
            selected = profile(args, cfg)
            authorize_codex(selected, root, codex_account_status)
            result = make_plan(planner_for(selected, cfg, root, args.repo),
                               read_bounded(args.request_file), files)
            save_json(args.out, result)
            result = {"plan": str(Path(args.out).resolve()), "tasks": len(result["tasks"]),
                      "next": "Read the spec, scopes and executable check commands, then run this plan"}
        elif command in ("run", "resume"):
            from .launcher import codex_account_status

            resume = command == "resume"
            run_dir = Path(args.run_dir).resolve() if args.run_dir else root / ".vanguard/runs" / uuid.uuid4().hex[:12]
            plan = load(run_dir / "plan.json" if resume else args.plan)
            repo = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))["repo"] if resume else args.repo
            saved = saved_runtime(run_dir) if resume else {}
            route_overrides = args.base_url or args.model or args.key_env
            if resume:
                require_resume_profile(saved, args.profile)
            if resume and not args.profile:
                selected = dict(saved_selection(saved))
                if route_overrides:
                    for route in saved.get("routes", {}).values():
                        backends = (selected["backend"], route["backend"])
                        if "claude" in backends and (
                            backends[0] != backends[1] or claude_transport(selected) != claude_transport(route)
                        ):
                            raise ValueError("Saved worker routes differ. Specify --profile explicitly to override.")
                for field in ("model", "base_url", "key_env"):
                    if getattr(args, field):
                        selected[field] = getattr(args, field)
                if selected["backend"] == "claude":
                    selected = configured_claude_route(selected)
            else:
                selected = profile(args, cfg)
            if saved:
                cfg = {**cfg, "continuation": saved.get("continuation", cfg.get("continuation", {}))}
            routes = dict(saved.get("routes", {})) if resume and not args.profile else {}
            for role in ("implementer", "reviewer", "researcher"):
                if role not in routes:
                    route_name = cfg.get("roles", {}).get(role)
                    routes[role] = (resolve_profile(cfg, route_name)[1]
                                    if route_name and not (resume or args.profile or args.model
                                                           or args.base_url or args.key_env)
                                    else selected)
            continuation = dict(cfg.get("continuation", {}))
            if args.max_sessions is not None:
                continuation["max_sessions"] = args.max_sessions
            if args.context_tokens is not None:
                continuation["context_tokens"] = args.context_tokens
            cfg = {**cfg, "continuation": continuation}
            runtime = {"selected": selected, "routes": routes, "continuation": continuation}
            if getattr(args, "base_head", None):
                runtime["base_head"] = args.base_head
            override_route = args.profile or route_overrides
            effective_routes = routes if saved.get("envelope_routes_version") == 1 and not override_route else None
            if effective_routes is None:
                effective_routes = {}
                for role, route in routes.items():
                    route = selected if override_route else route
                    effective_routes[role] = {**route, "api_timeout": cfg.get("api_timeout", 120)}
            for role in {task.get("role", "implementer") for task in plan["tasks"]}:
                route = effective_routes[role]
                if route["backend"] == "claude":
                    claude_key_env(route)
                authorize_codex(route, root, codex_account_status)

            def worker(task, directory, context):
                role = task.get("role", "implementer")
                if "envelope" in context:
                    route = effective_routes[role]
                    worker_cfg = {**cfg, "api_timeout": route["api_timeout"]}
                else:
                    route = selected if override_route else routes[role]
                    worker_cfg = cfg
                return worker_for(route, worker_cfg, root, args.max_turns)(task, directory, context)
            def progress(event, fields):
                tid = fields.get("task", "")
                if event == "context_rollover":
                    message = f"{tid}: сохранена контрольная точка, новый контекст {fields['session']}"
                elif event == "tool_completed":
                    message = f"{tid}: {fields['tool']}" + (" — ошибка" if fields["error"] else "")
                else:
                    message = f"{tid}: {event}"
                print(message, file=sys.stderr, flush=True)
            runner = Orchestrator(repo, plan, run_dir, worker=worker,
                                  max_workers=args.workers if args.workers is not None else cfg.get("max_workers", 1),
                                  timeout=cfg.get("check_timeout", 120), resume=resume,
                                  retry_failed=getattr(args, "retry_failed", False),
                                  skills_root=root / ".agents/skills", runtime=runtime,
                                  on_event=progress if args.progress else None,
                                  coordination_wait_seconds=cfg.get("coordination_wait_seconds", 86400),
                                  coordination_poll_seconds=cfg.get("coordination_poll_seconds", 2),
                                  coordination_lease_seconds=cfg.get("coordination_lease_seconds", 300),
                                  worker_routes=effective_routes, memory_settings=cfg.get("memory"),
                                  memory_path=(root / ".vanguard/memory.sqlite3"
                                               if cfg.get("memory", {}).get("backend") == "honcho" else None))
            result = runner.execute()
            print(json.dumps({"status": result["status"], "run_dir": str(run_dir),
                              "integration_branch": result["integration_branch"],
                              "integration_path": result["integration_path"],
                              "tasks": {k: v["status"] for k, v in result["tasks"].items()}}, ensure_ascii=False, indent=2))
            return 0 if result["status"] == "complete" else 75 if result["status"] == "paused" else 1
        elif command == "status":
            run_path = Path(args.run_dir)
            state_path = run_path / "state.json"
            coordination_path = run_path / "coordination.json"
            if state_path.is_file():
                result = json.loads(state_path.read_text(encoding="utf-8"))
                if coordination_path.is_file():
                    result["coordination"] = json.loads(coordination_path.read_text(encoding="utf-8"))
            elif coordination_path.is_file():
                coordination = json.loads(coordination_path.read_text(encoding="utf-8"))
                result = {"status": coordination.get("status", "unknown"), "coordination": coordination}
            else:
                raise FileNotFoundError(f"Vanguard run not found: {run_path}")
        elif command == "evidence":
            result = evidence_summary(args.run_dir, args.task, args.attempt)
            task_ids = {manifest["task_id"] for manifest in result["manifests"]}
            attempts = {(task_id, attempt): usage for task_id, attempt, usage in
                        _claude_attempts(Path(args.run_dir) / "evidence", task_ids)}
            for manifest in result["manifests"]:
                usage = attempts.get((manifest["task_id"], manifest["attempt"]))
                if usage is not None:
                    manifest["claude_sdk_usage"] = _claude_usage_totals([usage])
        elif command == "evidence-replay":
            result = replay_evidence(args.run_dir, args.check)
        elif command == "usage":
            result = usage_report(args.run_dir)
        elif command == "memory":
            if not args.repo:
                raise ValueError("memory requires --repo")
            if args.memory_command and (args.export or args.query):
                raise ValueError("Use --export or --query with memory search")
            project = str(Path(args.repo).resolve())
            dry_run = getattr(args, "dry_run", False)
            memory = Memory(root / ".vanguard/memory.sqlite3", cfg.get("memory"),
                            readonly=dry_run or args.memory_command == "status")
            if args.memory_command == "migrate":
                selection = json.loads(read_bounded(args.from_export, 1024 * 1024))
                result = memory.migrate(project, selection, dry_run=dry_run)
            elif args.memory_command == "flush":
                result = memory.flush(project, dry_run=dry_run)
            elif args.memory_command == "status":
                result = memory.status(project)
            elif args.memory_command == "retry":
                result = memory.retry(project)
            elif args.export:
                if Path(args.export).exists():
                    raise ValueError("Export file exists; choose a new path")
                result = {"exported": memory.export(project, args.export), "file": args.export}
            else:
                recall = memory.recall(project, args.query)
                result = recall if memory.backend == "honcho" else recall["facts"]
        elif command == "learn":
            learning_root = root / ".vanguard/learning"
            if args.learn_command == "status":
                runs_root = Path(args.runs_root) if args.runs_root else root / ".vanguard/runs"
                result = refresh_project_learning(runs_root, learning_root, args.repo)
                result["report_file"] = str(project_learning_dir(learning_root, args.repo) / "REPORT.md")
            else:
                result = review_learning(learning_root, args.repo, root / ".vanguard/memory.sqlite3",
                                         args.proposal, args.decision)
        elif command == "honcho-sync":
            result = honcho_sync(cfg, args.export_file, args.session)
        elif command == "anything":
            from .cli_anything import run_cli_anything
            return run_cli_anything(args.repo, root, args.hub_args, args.approve)
        elif command == "research":
            if args.research_command == "init":
                result = init_workspace(args.repo, args.slug, args.question)
            elif args.research_command == "status":
                result = research_status(args.workspace)
            elif args.research_command == "validate":
                result = validate_research_workspace(args.workspace)
            elif args.research_command == "checkpoint":
                result = research_checkpoint(args.workspace, args.done, args.next_action,
                                             args.phase, args.open_question)
            elif args.research_command == "propose-kb":
                research_config = cfg.get("research", {})
                kb_path = Path(args.kb_root) if args.kb_root else Path(research_config.get(
                    "knowledge_base", "../vanguard-knowledge-base"))
                if not kb_path.is_absolute():
                    kb_path = root / kb_path
                result = propose_kb(args.workspace, kb_path)
            elif args.research_command == "kb-init":
                research_config = cfg.get("research", {})
                kb_path = Path(args.path) if args.path else Path(research_config.get(
                    "knowledge_base", "../vanguard-knowledge-base"))
                if not kb_path.is_absolute():
                    kb_path = root / kb_path
                result = {"knowledge_base": init_knowledge_base(kb_path)}
            else:
                raise ValueError("Unknown research command")
        else:
            raise ValueError("Unknown command")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        print(f"Vanguard: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 130 if isinstance(exc, KeyboardInterrupt) else 1


if __name__ == "__main__":
    raise SystemExit(main())
