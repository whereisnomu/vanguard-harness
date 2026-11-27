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

from .agents import ChatClient, CodexClient, CodexWorker, HermesWorker, LocalWorker, make_plan, read_bounded
from .contracts import load
from .memory import Memory
from .process import git
from .runner import Orchestrator, save_json

ROOT = Path(__file__).resolve().parents[2]


def config(args):
    path = Path(args.config).resolve() if args.config else ROOT / "harness.toml"
    return tomllib.loads(path.read_text(encoding="utf-8")), path.parent


def profile(args, cfg):
    name = args.profile or cfg.get("default_profile", "lmstudio")
    result = dict(cfg["profiles"][name])
    for field in ("base_url", "model", "key_env"):
        if getattr(args, field, None):
            result[field] = getattr(args, field)
    return result


def client_for(p, cfg):
    return ChatClient(base_url=p.get("base_url", "http://127.0.0.1:1234/v1"), model=p.get("model"),
                      key_env=p.get("key_env", "LM_STUDIO_API_TOKEN"),
                      timeout=cfg.get("api_timeout", 120), max_tokens=cfg.get("max_tokens", 3072))


def planner_for(selected, cfg, root, cwd):
    if selected["backend"] != "codex":
        return client_for(selected, cfg)
    executable = selected.get("executable", "codex")
    if "/" in executable or "\\" in executable:
        executable = str((root / executable).resolve())
    elif not shutil.which(executable):
        raise ValueError(f"Codex CLI is not on PATH: {executable}")
    return CodexClient(executable, cwd, selected.get("model"), selected.get("worker_timeout", 300))


def worker_for(selected, cfg, root, max_turns=None, max_sessions=None, context_tokens=None):
    backend = selected["backend"]
    if backend == "hermes":
        exe = (root / selected["executable"]).resolve()
        if not exe.exists():
            raise ValueError(f"Hermes is not installed at {exe}")
        return HermesWorker(exe, root / selected["home"], selected.get("model"), selected.get("worker_timeout", 900))
    if backend == "codex":
        executable = selected.get("executable", "codex")
        if "/" in executable or "\\" in executable:
            executable = str((root / executable).resolve())
        return CodexWorker(executable, selected.get("model"),
                           selected.get("worker_timeout", 900))
    continuation = cfg.get("continuation", {})
    return LocalWorker(client_for(selected, cfg),
                       max_turns=max_turns if max_turns is not None else cfg.get("max_turns", 24),
                       max_sessions=max_sessions if max_sessions is not None else continuation.get("max_sessions", 8),
                       context_tokens=context_tokens if context_tokens is not None else continuation.get("context_tokens"))


def usage_report(directory):
    state = json.loads((Path(directory) / "state.json").read_text(encoding="utf-8"))
    usages = []
    tasks = {}
    for tid, record in state["tasks"].items():
        worker = record.get("worker", {})
        calls = worker.get("usage_by_call", [])
        tasks[tid] = {"status": record["status"], "backend": worker.get("backend"),
                      "model": worker.get("model"), "seconds": worker.get("seconds"),
                      "calls": len(calls) if calls else None}
    for trace in (Path(directory) / "evidence").glob("agent-*.json"):
        data = json.loads(trace.read_text(encoding="utf-8"))
        usages.extend(data.get("usage_by_call", []))
    totals = {}
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        values = [u[key] for u in usages if isinstance(u.get(key), int)]
        totals[key] = sum(values) if values else None
    return {"status": state["status"], "tasks": tasks, "tokens_reported_by_api": totals,
            "recorded_api_calls": len(usages),
            "note": "Missing usage is unknown, not zero. Saved failed attempts are included; requests "
                    "without a returned usage record remain unknown. "
                    "Token counts are not subscription limits or monetary cost."}


def installed(name):
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def doctor(cfg, root):
    p = cfg["profiles"][cfg.get("default_profile", "lmstudio")]
    client = client_for(p, {**cfg, "api_timeout": 3})
    try:
        api = {"reachable": True, "models": client.models()}
    except Exception as exc:
        api = {"reachable": False, "reason": str(exc)}
    hermes = root / cfg["profiles"]["hermes"]["executable"]
    ouroboros = root / ".tools/ouroboros-env/Scripts/ooo.exe"
    return {"python": sys.version.split()[0], "harness": installed("vanguard-harness"),
            "git": shutil.which("git"), "uv": shutil.which("uv"), "model_api": api,
            "hermes_installed": hermes.exists(), "hermes_executable": str(hermes),
            "ouroboros_installed": ouroboros.exists(), "honcho_sdk": installed("honcho-ai"),
            "honcho_key_configured": bool(os.environ.get(cfg["memory"]["honcho_key_env"])),
            "project_skills": sorted(p.parent.name for p in (root / ".agents/skills").glob("*/SKILL.md")),
            "memory_backend": "sqlite (local); Honcho requires explicit sync"}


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
    u = sub.add_parser("usage", help="Summarize observed worker calls and API usage; no model call")
    u.add_argument("run_dir")
    m = sub.add_parser("memory")
    m.add_argument("--repo", required=True)
    m.add_argument("--query", default="")
    m.add_argument("--export")
    h = sub.add_parser("honcho-sync", help="Upload an explicit memory export to Honcho")
    h.add_argument("export_file")
    h.add_argument("--session", required=True)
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
        cfg, root = config(args)
        command = args.command
        if command == "doctor":
            result = doctor(cfg, root)
        elif command == "start":
            from .launcher import menu
            return menu(cfg, root)
        elif command == "validate":
            plan = load(args.plan)
            result = {"valid": True, "name": plan["name"], "tasks": len(plan["tasks"])}
        elif command == "models":
            result = client_for(profile(args, cfg), cfg).models()
        elif command == "plan":
            if Path(args.out).exists():
                raise ValueError("Output plan already exists; choose a new path")
            files = git(args.repo, "ls-files").splitlines()
            from .agents import private
            files = [f for f in files if not private(f)]
            result = make_plan(planner_for(profile(args, cfg), cfg, root, args.repo),
                               read_bounded(args.request_file), files)
            save_json(args.out, result)
            result = {"plan": str(Path(args.out).resolve()), "tasks": len(result["tasks"]),
                      "next": "Read the spec, scopes and executable check commands, then run this plan"}
        elif command in ("run", "resume"):
            resume = command == "resume"
            run_dir = Path(args.run_dir).resolve() if args.run_dir else root / ".vanguard/runs" / uuid.uuid4().hex[:12]
            plan = load(run_dir / "plan.json" if resume else args.plan)
            repo = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))["repo"] if resume else args.repo
            runtime_path = run_dir / "runtime.json"
            saved_runtime = json.loads(runtime_path.read_text(encoding="utf-8")) if resume and runtime_path.exists() else {}
            selected = (dict(saved_runtime["selected"]) if saved_runtime and not args.profile
                        else profile(args, cfg))
            for field in ("model", "base_url", "key_env"):
                if getattr(args, field):
                    selected[field] = getattr(args, field)
            if saved_runtime:
                cfg = {**cfg, "continuation": saved_runtime.get("continuation", cfg.get("continuation", {}))}
            routes = saved_runtime.get("routes", {}) if saved_runtime and not args.profile else {}
            for role in ("implementer", "reviewer", "researcher"):
                if role not in routes:
                    routes[role] = (selected if args.profile or args.model or args.base_url or args.key_env
                                    else cfg["profiles"][cfg.get("roles", {}).get(
                        role, cfg.get("default_profile", "lmstudio"))])
            continuation = dict(cfg.get("continuation", {}))
            if args.max_sessions is not None:
                continuation["max_sessions"] = args.max_sessions
            if args.context_tokens is not None:
                continuation["context_tokens"] = args.context_tokens
            cfg = {**cfg, "continuation": continuation}
            runtime = {"selected": selected, "routes": routes, "continuation": continuation}
            def worker(task, directory, context):
                role = task.get("role", "implementer")
                route = selected if args.profile else routes[role]
                # CLI endpoint overrides are intentional and take precedence over configured roles.
                if args.base_url or args.model or args.key_env:
                    route = selected
                return worker_for(route, cfg, root, args.max_turns)(task, directory, context)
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
                                  on_event=progress if args.progress else None)
            result = runner.execute()
            print(json.dumps({"status": result["status"], "run_dir": str(run_dir),
                              "integration_branch": result["integration_branch"],
                              "integration_path": result["integration_path"],
                              "tasks": {k: v["status"] for k, v in result["tasks"].items()}}, ensure_ascii=False, indent=2))
            return 0 if result["status"] == "complete" else 75 if result["status"] == "paused" else 1
        elif command == "status":
            result = json.loads((Path(args.run_dir) / "state.json").read_text(encoding="utf-8"))
        elif command == "usage":
            result = usage_report(args.run_dir)
        elif command == "memory":
            memory = Memory(root / ".vanguard/memory.sqlite3")
            project = str(Path(args.repo).resolve())
            if args.export:
                if Path(args.export).exists():
                    raise ValueError("Export file exists; choose a new path")
                result = {"exported": memory.export(project, args.export), "file": args.export}
            else:
                result = memory.search(project, args.query)
        elif command == "honcho-sync":
            result = honcho_sync(cfg, args.export_file, args.session)
        else:
            raise ValueError("Unknown command")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        print(f"Vanguard: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 130 if isinstance(exc, KeyboardInterrupt) else 1


if __name__ == "__main__":
    raise SystemExit(main())
