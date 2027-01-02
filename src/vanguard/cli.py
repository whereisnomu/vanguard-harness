"""Small CLI: configuration, model planning, execution, evidence and memory."""

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tomllib
import traceback
import uuid
from pathlib import Path

from . import __version__, approvals, paths, requirements_intake
from .agents import (CodexClient, CodexWorker, HermesClient, HermesWorker, LocalWorker,
                     hermes_config_preflight, make_plan, read_bounded)
from .contracts import load
from .capabilities import capability_report
from .evaluation_replay import SAFE_CHECKS, replay as replay_evidence, summary as evidence_summary
from .gate import evaluate as evaluate_gate
from .local_run_quality import evaluate_quality_files, quality_exit_code
from .evaluation import Evaluation
from .memory import Memory
from .opencode_adapter import OpenCodeClient, OpenCodeWorker
from .learning import project_learning_dir, refresh_project_learning, review_learning
from .process import CHECK_ENV_ALLOWLIST, git, python_executable, run
from .profiles import (HTTP_BACKENDS, authorize_codex, claude_key_env, claude_transport,
                       configured_claude_route, require_resume_profile, resolve_profile, saved_runtime, saved_selection)
from .research import checkpoint as research_checkpoint
from .research import init_knowledge_base, init_workspace, propose_kb, status as research_status
from .research import validate_workspace as validate_research_workspace
from .runner import Orchestrator, save_json
from .skills import scan as scan_skills

ROOT = paths.install_root()


def config_info(args):
    """Return ``(config, root, config_path, source)``.

    ``root`` stays the directory that owns state (``<root>/.vanguard``) so every
    existing state path keeps working. When no configuration exists yet the
    packaged defaults are used and state goes to the user data directory.
    """
    path, source = paths.resolve_config(getattr(args, "config", None))
    if path is None:
        return paths.default_config(), paths.data_root(), None, source
    if not path.is_file():
        raise FileNotFoundError(
            f"No harness.toml at {path} (from {source}). Run `vanguard init` or pass an existing --config path.")
    return tomllib.loads(path.read_text(encoding="utf-8")), path.parent, path, source


def config(args):
    cfg, root, _, _ = config_info(args)
    return cfg, root


def resolve_install_path(root, value):
    """Resolve a config path that may be absolute or install-relative."""
    candidate = Path(value).expanduser()
    if candidate.is_absolute():
        return candidate
    local = Path(root) / candidate
    if local.exists():
        return local
    return paths.install_root() / candidate


def dry_run_plan(plan, repo, run_dir, cfg, *, resume=False):
    """Describe exactly what `run`/`resume` would execute without starting anything."""
    from .gate import evaluate as evaluate_gate

    def resolved(commands):
        return [[python_executable() if part == "{python}" else part for part in argv]
                for argv in commands]

    tasks = []
    writable = set()
    for task in plan.get("tasks", []):
        writable.update(task.get("paths", []))
        entry = {"id": task["id"], "title": task.get("title", ""),
                 "depends_on": task.get("depends_on", []), "paths": task.get("paths", []),
                 "checks": resolved(task.get("checks", []))}
        if "red" in task:
            entry["red"] = task["red"]
        tasks.append(entry)
    from .check_runtime import validate_check_settings

    check_settings = cfg.get("checks", {})
    check_backend = validate_check_settings(check_settings)
    inherit = bool(check_settings.get("inherit_env", False))
    return {"status": "dry-run", "resume": resume, "repo": str(Path(repo).resolve()),
            "run_dir": str(Path(run_dir).resolve()), "would_dispatch": False,
            "tasks": tasks, "integration_checks": resolved(plan.get("integration_checks", [])),
            "quality": cfg.get("quality", {}), "execution_budget": cfg.get("execution_budget", {}),
            "writable_paths": sorted(writable),
            "environment": {"checks_backend": check_backend,
                            "checks_inherit_env": inherit,
                            "allowlist": [] if inherit else sorted(CHECK_ENV_ALLOWLIST)},
            "approval": evaluate_gate(plan),
            "note": "Nothing was started; no worktree, run directory, worker or check was created."}


def profile(args, cfg):
    _, result = resolve_profile(cfg, args.profile)
    for field in ("base_url", "model", "key_env"):
        if getattr(args, field, None):
            result[field] = getattr(args, field)
    return configured_claude_route(result) if result["backend"] == "claude" else result


def client_for(p, cfg, *, local_only=False):
    from .context_client import BudgetedChatClient

    compatible = p.get("backend") == "openai-compatible"
    return BudgetedChatClient(base_url=p.get("base_url", "http://127.0.0.1:1234/v1"), model=p.get("model"),
                      key_env=p.get("key_env", None if compatible else "LM_STUDIO_API_TOKEN"),
                      require_key=compatible and bool(p.get("key_env")),
                      max_tokens_field=p.get("max_tokens_field", "max_tokens"),
                      send_temperature=p.get("send_temperature", True),
                      timeout=cfg.get("api_timeout", 120), max_tokens=cfg.get("max_tokens", 3072),
                      prompt_cache_key=p.get("prompt_cache_key"),
                      prompt_cache_retention=p.get("prompt_cache_retention"), local_only=local_only,
                      seed=p.get("seed"))


def planner_for(selected, cfg, root, cwd):
    if selected["backend"] == "opencode":
        return OpenCodeClient(selected.get("executable", "opencode"), cwd, selected.get("model"),
                              selected.get("worker_timeout", 300))

    if selected["backend"] == "claude":
        from .claude import ClaudeClient

        route = claude_transport(selected)
        return ClaudeClient(cwd, route.key_env, selected.get("model"),
                            selected.get("worker_timeout", 300), transport=route)
    if selected["backend"] != "codex":
        if selected["backend"] == "hermes":
            executable = selected.get("executable", "hermes")
            if "/" in executable or "\\" in executable:
                executable = str(resolve_install_path(root, executable))
            elif not shutil.which(executable):
                raise ValueError(f"Hermes CLI is not on PATH: {executable}")
            home = selected.get("home", ".tools/hermes-home")
            home = str(resolve_install_path(root, home))
            return HermesClient(executable, home, cwd, selected.get("model"),
                                selected.get("worker_timeout", 300), selected.get("provider"))
        return client_for(selected, cfg)
    executable = selected.get("executable", "codex")
    if "/" in executable or "\\" in executable:
        executable = str(resolve_install_path(root, executable))
    elif not shutil.which(executable):
        raise ValueError(f"Codex CLI is not on PATH: {executable}")
    return CodexClient(executable, cwd, selected.get("model"), selected.get("worker_timeout", 300),
                       selected.get("windows_sandbox"), selected.get("reasoning_effort"))


def web_search_settings(cfg):
    settings = cfg.get("web_search", {})
    if not isinstance(settings, dict) or type(settings.get("enabled", False)) is not bool:
        raise ValueError("[web_search].enabled must be a boolean")
    return settings


def worker_for(selected, cfg, root, max_turns=None, max_sessions=None, context_tokens=None):
    from .profiles import local_fallback

    fallback = local_fallback(selected)
    backend = selected["backend"]
    if backend == "opencode":
        return OpenCodeWorker(selected.get("executable", "opencode"), selected.get("model"),
                              selected.get("worker_timeout", 900))

    if backend == "claude":
        from .claude import ClaudeWorker

        route = claude_transport(selected)
        return ClaudeWorker(route.key_env, selected.get("model"),
                            selected.get("worker_timeout", 900), transport=route)
    if backend == "hermes":
        exe = resolve_install_path(root, selected["executable"])
        if not exe.exists():
            raise ValueError(f"Hermes is not installed at {exe}")
        return HermesWorker(exe, resolve_install_path(root, selected["home"]), selected.get("model"),
                            selected.get("worker_timeout", 900), selected.get("provider"))
    if backend == "codex":
        executable = selected.get("executable", "codex")
        if "/" in executable or "\\" in executable:
            executable = str(resolve_install_path(root, executable))
        return CodexWorker(executable, selected.get("model"),
                           selected.get("worker_timeout", 900), selected.get("windows_sandbox"),
                           selected.get("reasoning_effort"))
    continuation = cfg.get("continuation", {})
    from .intake_workflow import context_limit

    requested_context = context_tokens if context_tokens is not None else continuation.get("context_tokens")
    show_budget_signal = continuation.get("show_budget_signal", False)
    if not isinstance(show_budget_signal, bool):
        raise ValueError("[continuation].show_budget_signal must be a boolean")
    search = web_search_settings(cfg)
    endpoint = search.get("endpoint")
    if search.get("enabled") and "endpoint" not in search:
        endpoint = os.environ.get("OBSCURA_CDP_ENDPOINT")
    return LocalWorker(client_for(selected, cfg),
                       max_turns=max_turns if max_turns is not None else cfg.get("max_turns", 24),
                       max_sessions=max_sessions if max_sessions is not None else continuation.get("max_sessions", 8),
                       context_tokens=context_limit(requested_context) if requested_context is not None else None,
                       web_search_enabled=search.get("enabled", False),
                       web_search_endpoint=endpoint,
                       fallback_client=client_for(fallback, cfg, local_only=True) if fallback else None,
                       handoff_policy=continuation.get("handoff"), show_budget_signal=show_budget_signal)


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
            "api_cache": _api_cache_metrics(usages),
            "quality": _quality_metrics(directory, state),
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


def _quality_metrics(directory, state):
    """Summarise attempts, repair passes and first-attempt passes from saved evidence."""
    evidence = Path(directory) / "evidence"
    tasks = {}
    for tid, record in state.get("tasks", {}).items():
        attempts = record.get("attempt")
        attempts = attempts if type(attempts) is int and attempts >= 0 else None
        repairs = None
        if attempts:
            total = 0
            for number in range(1, attempts + 1):
                try:
                    data = json.loads((evidence / f"{tid}-{number}.json").read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    total = None
                    break
                entries = data.get("repairs") if isinstance(data, dict) else None
                total += len(entries) if isinstance(entries, list) else 0
            repairs = total
        status = record.get("status")
        first_pass = (repairs == 0) if status == "merged" and repairs is not None else None
        tasks[tid] = {"status": status, "attempts": attempts, "repairs": repairs,
                      "first_pass": first_pass}
    known = [task["first_pass"] for task in tasks.values() if task["first_pass"] is not None]
    measured = [task["repairs"] for task in tasks.values() if task["repairs"] is not None]
    repaired = sum(1 for count in measured if count > 0)
    return {"tasks": tasks,
            "first_pass": {"passed": sum(known), "known": len(known),
                           "unknown": len(tasks) - len(known)},
            "repaired_tasks": repaired, "measured_tasks": len(measured),
            "repair_rate": round(repaired / len(measured), 4) if measured else None,
            "gate": _gate_quality(directory)}


def _gate_quality(directory):
    """Summarise the approval gate decision from the saved plan, when present."""
    try:
        plan = json.loads((Path(directory) / "plan.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(plan, dict):
        return None
    decision = evaluate_gate(plan)
    return {"required": decision["required"],
            "derived_required": decision["derived"]["required"],
            "declared_required": decision["declared"]["required"],
            "reasons": decision["summary"][:20]}


def _cached_input_tokens(usage):
    details = usage.get("prompt_tokens_details")
    candidates = [details.get("cached_tokens") if isinstance(details, dict) else None,
                  usage.get("cached_input_tokens"), usage.get("cache_read_input_tokens")]
    input_details = usage.get("input_token_details")
    if isinstance(input_details, dict):
        candidates.append(input_details.get("cache_read"))
    for value in candidates:
        if type(value) is int and value >= 0:
            return value
    return None


def _api_cache_metrics(usages):
    prompt_total = cached_total = measured = 0
    for usage in usages:
        if not isinstance(usage, dict):
            continue
        prompt = usage.get("prompt_tokens")
        if type(prompt) is not int or prompt < 0:
            prompt = usage.get("input_tokens")
        cached = _cached_input_tokens(usage)
        if type(prompt) is not int or prompt < 0 or cached is None:
            continue
        prompt_total += prompt
        cached_total += min(cached, prompt)
        measured += 1
    if not measured:
        return {"measured_calls": 0, "prompt_tokens": None, "cached_tokens": None, "hit_ratio": None}
    return {"measured_calls": measured, "prompt_tokens": prompt_total, "cached_tokens": cached_total,
            "hit_ratio": round(cached_total / prompt_total, 4) if prompt_total else None}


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


def outcome_summary(directory):
    """Return current outcomes only when controller events and artifacts still verify."""
    from .artifacts import ArtifactCollector
    from .outcomes import OutcomeStore

    root = Path(directory).expanduser().resolve()
    state = json.loads((root / "state.json").read_text(encoding="utf-8"))
    run_id = state.get("run_id")
    result = {"version": 1, "run_id": run_id, "tasks": {}}
    tasks = state.get("tasks", {})
    plan_path = root / "plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8")) if plan_path.is_file() else {}
    definitions = {task.get("id"): task for task in plan.get("tasks", [])}
    collector = ArtifactCollector(root)
    for task_id, record in tasks.items():
        attempt = record.get("attempt")
        row = {"status": "unknown", "execution_status": record.get("status", "unknown"),
               "attempt": attempt, "criteria": [], "uncertainty": "No trusted current-attempt outcome records"}
        result["tasks"][task_id] = row
        if type(attempt) is not int or attempt < 1:
            row["uncertainty"] = "Task has no valid current attempt"
            continue
        try:
            _, manifest = Evaluation(root, run_id).read(task_id, attempt)
            outcome_doc = OutcomeStore(root, run_id).read(task_id, attempt)
            candidates = [event.get("revision") for event in manifest["events"]
                          if event.get("kind") == "candidate" and event.get("phase") == "commit"
                          and event.get("source") == "controller" and event.get("revision")]
            accepted = []
            for item in outcome_doc["outcomes"]:
                verdict = item.get("verdict")
                trusted = (item.get("observer") == "controller" and verdict in {"pass", "fail", "blocked"}
                           and item.get("revision") in candidates and item.get("artifacts"))
                if trusted:
                    for pointer in item["artifacts"]:
                        stored = dict(pointer)
                        artifact_revision = stored.pop("revision", None)
                        if artifact_revision != item["revision"]:
                            trusted = False
                            break
                        collector.validate(stored)
                entry_status = verdict if trusted else "unknown"
                row["criteria"].append({"criterion_id": item.get("criterion_id"), "status": entry_status,
                                        "revision": item.get("revision") if trusted else None,
                                        "artifact_paths": [p.get("path") for p in item.get("artifacts", [])]
                                        if trusted else []})
                if trusted:
                    accepted.append(entry_status)
            required = {o["id"] for o in definitions.get(task_id, {}).get("outcomes", [])
                        if o.get("required") is True}
            by_id = {entry.get("criterion_id"): entry["status"] for entry in row["criteria"]}
            if required and all(by_id.get(criterion) == "pass" for criterion in required):
                row["status"] = "pass"
                row["uncertainty"] = None
            elif any(by_id.get(criterion) == "fail" for criterion in required):
                row["status"] = "fail"
                row["uncertainty"] = None
            elif any(by_id.get(criterion) == "blocked" for criterion in required):
                row["status"] = "blocked"
                row["uncertainty"] = None
            elif not required and accepted:
                row["status"] = "unknown"
                row["uncertainty"] = "No required criteria are defined for this task"
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
            row["uncertainty"] = "Current evidence is missing, stale, or invalid"
    return result


def scorecard_summary(directory):
    from .scorecard import build_scorecard

    root = Path(directory).expanduser().resolve()
    state = json.loads((root / "state.json").read_text(encoding="utf-8"))
    evaluation = Evaluation(root, state.get("run_id"))
    events = {}
    for task_id, record in state.get("tasks", {}).items():
        count = record.get("attempt")
        if type(count) is not int or not 1 <= count <= 100:
            continue
        events[task_id] = []
        for attempt in range(1, count + 1):
            try:
                _, document = evaluation.read(task_id, attempt)
                events[task_id].append(document["events"])
            except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
                events[task_id].append([])
    return {"version": 1, **build_scorecard(state, events, usage={"coverage": "unknown"}),
            "uncertainty": "Usage and cost are unknown unless independently recorded"}


def release_status(directory):
    """Return a compact evidence handoff without implying controller acceptance."""
    from .reconciliation import budget_diagnostic, handoff_summary

    root = Path(directory).expanduser().resolve()
    state = json.loads((root / "state.json").read_text(encoding="utf-8"))
    tasks = state.get("tasks", {})
    workers = [record["worker"] for record in tasks.values()
               if isinstance(record, dict) and isinstance(record.get("worker"), dict)]
    routes = sorted({(worker.get("backend"), worker.get("provider"), worker.get("model"))
                     for worker in workers}, key=lambda route: tuple(value or "" for value in route))
    backend, provider, model = routes[0] if len(routes) == 1 else (None, None, None)
    runtime_path = root / "runtime.json"
    try:
        runtime = json.loads(runtime_path.read_text(encoding="utf-8")) if runtime_path.is_file() else {}
    except (OSError, ValueError, TypeError):
        runtime = {}
    effective_routes = runtime.get("routes", {}) if isinstance(runtime, dict) else {}
    if not effective_routes and isinstance(runtime, dict) and isinstance(runtime.get("selected"), dict):
        effective_routes = {"selected": runtime["selected"]}

    def route_report(route):
        report = capability_report(route, local_browser=bool(route.get("local_browser", False)))
        if "local_browser" not in route:
            report["capabilities"]["local_browser"].update(
                status="unknown", evidence="not-recorded",
                reason="The saved effective route does not record browser integration.")
        return report

    capabilities = {name: route_report(route) for name, route in effective_routes.items()
                    if isinstance(name, str) and isinstance(route, dict)}
    if not capabilities:
        fallback = {"backend": backend}
        fallback_report = route_report(fallback)
        if "local_browser" not in runtime.get("selected", {}) if isinstance(runtime, dict) \
                and isinstance(runtime.get("selected"), dict) else True:
            fallback_report["capabilities"]["local_browser"].update(
                status="unknown", evidence="not-recorded",
                reason="The saved task metadata does not identify browser integration.")
        capabilities = {"saved-worker-metadata": fallback_report}
    return {
        "version": 1,
        "run_id": state.get("run_id"),
        "status": state.get("status", "unknown"),
        "profile": {"backend": backend, "provider": provider, "model": model,
                    "selection": "saved task worker metadata" if backend else "unknown"},
        "capabilities": capabilities,
        "deadline": budget_diagnostic(root),
        "outcomes": outcome_summary(root),
        "scorecard": scorecard_summary(root),
        "handoffs": handoff_summary(root, state),
        "live_gates": {
            "ui": {"status": "not_run", "evidence": None,
                   "reason": "Requires controller-run live UI scenarios."},
            "vscode_native_ui": {"status": "blocked", "evidence": None,
                                 "reason": "Disposable VS Code browser/native verification is controller-owned; "
                                          "worker cannot provide the required UI verdict."},
            "baseline_comparison": {"status": "not_run", "evidence": None,
                                    "reason": "Requires paired baseline and candidate results."},
        },
        "controller_gate": {"status": "not_decided", "release_claim": False},
    }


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


def _inside(path, parent):
    try:
        return Path(path).resolve().is_relative_to(Path(parent).resolve())
    except (OSError, ValueError):
        return False


def doctor(cfg, root, info=None):
    info = info or paths.describe()
    p = cfg.get("profiles", {}).get("lmstudio", {})
    client = client_for(p, {**cfg, "api_timeout": 3})
    try:
        api = {"reachable": True, "models": client.models()}
    except Exception as exc:
        api = {"reachable": False, "reason": str(exc)}
    hermes_profile = cfg.get("profiles", {}).get("hermes", {})
    configured = hermes_profile.get("executable")
    hermes = resolve_install_path(root, configured) if configured else None
    hermes_home = resolve_install_path(root, hermes_profile.get("home", ".tools/hermes-home"))
    hermes_cli = {"reachable": False, "reason": "Hermes executable is not installed"}
    if hermes is not None and hermes.exists():
        # Version probing must not load the project provider/auth configuration or start inference.
        result = run([str(hermes), "--version"], root, 5)
        hermes_cli = {"reachable": result["code"] == 0, "code": result["code"],
                      "version": result["output"].strip()[-500:]}
    ouroboros = resolve_install_path(root, ".tools/ouroboros-env/Scripts/ooo.exe")
    skills = info["skills"]
    skill_entries = scan_skills(skills["dir"])
    invalid_skills = [{"name": entry["name"], "errors": entry["errors"]}
                      for entry in skill_entries if not entry["valid"]]
    mcp_available = importlib.util.find_spec("mcp") is not None
    default_profile = cfg.get("default_profile")
    selected = (cfg.get("profiles", {}).get(default_profile) or {})
    selected_exe = selected.get("executable")
    selected_path = resolve_install_path(root, selected_exe) if selected_exe else None
    warnings = []
    if info["config"]["source"] == paths.MISSING:
        warnings.append("No harness.toml was found; packaged defaults are active. Run `vanguard init`.")
    packaged = paths.is_packaged_install()
    for label, value in (("Configuration", info["config"]["path"]), ("State", info["state"])):
        if packaged and value and _inside(value, info["install_root"]):
            warnings.append(f"{label} lives inside the installation ({info['install_root']}); "
                            "a package-manager upgrade can replace it.")
    if not mcp_available:
        warnings.append("The `mcp` package is not importable in this interpreter; "
                        "`vanguard connect` would register a server that cannot start.")
    if selected_path is not None and not selected_path.exists():
        warnings.append(f"Default profile '{default_profile}' points to a missing executable: {selected_path}")
    if invalid_skills:
        warnings.append("Invalid project skills: " + ", ".join(item["name"] for item in invalid_skills))
    return {"python": sys.version.split()[0], "harness": installed("vanguard-harness"),
            "git": shutil.which("git"), "uv": shutil.which("uv"), "model_api": api,
            "hermes_installed": bool(hermes and hermes.exists()),
            "hermes_executable": str(hermes) if hermes else None,
            "hermes": {"cli": hermes_cli, "home": str(hermes_home),
                       "provider": hermes_profile.get("provider"),
                       "preflight": (hermes_config_preflight(
                           hermes, hermes_home, root, hermes_profile.get("provider"),
                           hermes_profile.get("model")) if hermes else {"ready": False,
                                                                       "issues": ["not configured"]}),
                       "auth": "not probed; authenticate Hermes explicitly"},
            "ouroboros_installed": ouroboros.exists(), "honcho_sdk": installed("honcho-ai"),
            "claude_sdk": _claude_diagnostics(cfg),
            "honcho_key_configured": bool(os.environ.get(cfg.get("memory", {}).get("honcho_key_env", ""))),
            "project_skills": skills["available"],
            "skills_validation": {"checked": len(skill_entries),
                                  "valid": len(skill_entries) - len(invalid_skills),
                                  "invalid": invalid_skills},
            "mcp_available": mcp_available,
            "config": info["config"], "paths": info, "warnings": warnings,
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
    p = argparse.ArgumentParser(
        description="Vanguard: specification -> task DAG -> checked integration",
        epilog="Configuration order: --config, VANGUARD_CONFIG, ./harness.toml, "
               "%LOCALAPPDATA%/vanguard/harness.toml, the install root, packaged defaults. "
               "Run `vanguard init` to create the user-level file and `vanguard paths` to see what wins.",
    )
    p.add_argument("--version", action="version", version=f"vanguard-harness {__version__}")
    p.add_argument("--config", help="Path to harness.toml")
    p.add_argument("--debug", action="store_true", help="Show a traceback instead of a one-line error")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("client-info", help="Report client and provider evidence from the local environment")
    citations = sub.add_parser("verify-citations", help="Check code locations against a Git commit")
    citations.add_argument("--repo", required=True)
    citations.add_argument("--revision", default="HEAD")
    citations.add_argument("--file", required=True, help="JSON array of code citations")
    citations.add_argument("--claims", help="JSON array of claims with citation_ids")
    policy = sub.add_parser("explain-policy", help="Describe configured worker data boundaries")
    policy.add_argument("--plan", required=True)
    policy.add_argument("--profile", help="Explicit profile for all roles")
    revision = sub.add_parser("revise-plan", help="Write a new plan for review without starting a run")
    revision.add_argument("--parent", required=True)
    revision.add_argument("--candidate", required=True)
    revision.add_argument("--reason", required=True)
    revision.add_argument("--evidence", action="append", required=True)
    revision.add_argument("--out", required=True, help="New JSON file; existing files are never overwritten")
    app_config = sub.add_parser("app-config", help="Inspect and transact one disposable app setting")
    app_actions = app_config.add_subparsers(dest="app_config_action", required=True)
    for action in ("inspect", "apply", "verify", "reconcile", "rollback"):
        operation = app_actions.add_parser(action)
        operation.add_argument("--run-root", required=True,
                               help="Disposable app profile root; never the primary profile")
        operation.add_argument("--adapter", choices=("vscode-settings",), required=True)
        operation.add_argument("--target", default="User/settings.json")
        if action != "inspect":
            operation.add_argument("--operation-id", required=True)
        if action == "apply":
            operation.add_argument("--value", type=int, required=True)
    sub.add_parser("doctor", help="Inspect installed tools and the local API; no inference")
    toolchain = sub.add_parser("toolchain-fingerprint", help="Show the verified current Python toolchain identity")
    toolchain.add_argument("--json", action="store_true", help="Emit the canonical fingerprint document")
    sub.add_parser("models", help="List models exposed by the selected API")
    sub.add_parser("start", help="Open the interactive local-agent launcher")
    document = sub.add_parser("document", help="Generate local documents with LaTeX mathematics")
    document_sub = document.add_subparsers(dest="document_command", required=True)
    render = document_sub.add_parser("render", help="Render structured JSON to new files")
    render.add_argument("input", help="UTF-8 document JSON")
    render.add_argument("--output", required=True, help="Output path without extension")
    render.add_argument("--format", nargs="+", choices=("md", "tex", "pdf", "docx"),
                        default=("tex", "pdf"), help="Formats to generate")
    render.add_argument("--font", help="TrueType font for PDF body text, including a custom font")
    render.add_argument("--fetch", action="store_true", help="Allow Tectonic to download missing packages")
    from .code_search import MODES
    search = sub.add_parser("search-code", help="Search a relative file or directory")
    search.add_argument("query")
    search.add_argument("--path", required=True)
    search.add_argument("--mode", choices=MODES, default="literal")
    init = sub.add_parser("init", help="Write a user-level harness.toml outside the installation")
    init.add_argument("--force", action="store_true", help="Overwrite an existing configuration file")
    paths_parser = sub.add_parser("paths", help="Print resolved config, state and asset paths")
    paths_parser.add_argument("--format", choices=("text", "json"), default="json")
    update_parser = sub.add_parser(
        "update", help="Check the upstream repository for a newer release and update this install",
    )
    update_parser.add_argument("--check", action="store_true",
                               help="Only check the latest release; do not update")
    update_parser.add_argument("--dry-run", action="store_true",
                               help="Show the update command without running it")
    update_parser.add_argument("--repository", default=None,
                               help=f"GitHub repository owner/name (default {os.environ.get('VANGUARD_UPDATE_REPOSITORY') or 'whereisnomu/vanguard-harness'})")
    context = sub.add_parser("context", help="Read the selected project's bounded run context")
    context.add_argument("--repo", required=True, help="Explicit project root")
    context.add_argument("--format", choices=("text", "json"), default="text")
    analyze = sub.add_parser(
        "analyze", help="Report bounded, local static project evidence",
        description="Inspect one project: vanguard analyze --repo . (Markdown by default). "
                    "Observed means a source signal; declared means a docs/config signal. "
                    "Not_found means absent within the scan; unknown means insufficient or conflicting evidence. "
                    "Nothing is marked tested. Limits: 1,000 files, 1 MiB per file, 10 MiB total. "
                    "This does not evaluate model quality or install per-request hooks.",
    )
    analyze.add_argument("--repo", required=True, help="Explicit local project root (e.g. .)")
    analyze.add_argument("--format", choices=("markdown", "json"), default="markdown")
    connect = sub.add_parser("connect", help="Connect a chat client to the persistent Vanguard MCP server")
    connect_sub = connect.add_subparsers(dest="client", required=True)
    for client, help_text in (
        ("codex", "Connect Codex CLI/Desktop and install the Vanguard skill"),
        ("opencode", "Connect OpenCode and install the Vanguard skill"),
        ("pi", "Configure Pi and the shared Vanguard skill"),
    ):
        client_parser = connect_sub.add_parser(client, help=help_text)
        if client == "codex":
            client_parser.add_argument("--auto-route", action="store_true",
                                       help="Install global Codex guidance for automatic Vanguard routing")
        client_parser.add_argument("--auto-context", action="store_true", help="Manage a project-local hook")
        client_parser.add_argument("--auto-goal", action="store_true", help="Manage a project-local goal hook")
        client_parser.add_argument("--repo", help="Explicit project root for a project-local adapter")
        operations = client_parser.add_mutually_exclusive_group()
        for operation in ("preview", "install", "status", "remove"):
            operations.add_argument(f"--{operation}", dest="auto_context_operation", action="store_const",
                                    const=operation, help=f"{operation.capitalize()} the auto-context adapter")
    connect_check = connect_sub.add_parser(
        "check", help="Check client registration and local MCP handshake",
        epilog="OpenCode lookup order: PATH, VANGUARD_OPENCODE_EXE (absolute path, no quotes or arguments), "
               "then %LOCALAPPDATA%/Programs/ai.opencode.desktop/resources/opencode-cli.exe. "
               "An invalid override stops lookup when OpenCode is not on PATH.",
    )
    connect_check.add_argument("check_client", choices=("codex", "opencode", "pi"))
    sessions = sub.add_parser("sessions", help="Browse local agent history and prepare a reviewed handoff")
    sessions_sub = sessions.add_subparsers(dest="sessions_command", required=True)
    session_list = sessions_sub.add_parser("list", help="List session metadata for one client")
    session_list.add_argument("--client", choices=("harness", "codex", "opencode", "pi"), required=True)
    session_list.add_argument("--repo", default=".")
    session_list.add_argument("--limit", type=int, default=20)
    session_list.add_argument("--all-projects", action="store_true",
                              help="List metadata from other projects; contents still require an exact ID")
    session_show = sessions_sub.add_parser("show", help="Show a bounded excerpt from one exact session ID")
    session_show.add_argument("--client", choices=("harness", "codex", "opencode", "pi"), required=True)
    session_show.add_argument("--id", required=True)
    session_show.add_argument("--repo", default=".")
    session_search = sessions_sub.add_parser("search", help="Search bounded session metadata or selected-project content")
    session_search.add_argument("--query", required=True)
    session_search.add_argument("--client", choices=("all", "harness", "codex", "opencode", "pi"), default="all")
    session_search.add_argument("--repo", help="Git project; required with --content")
    session_search.add_argument("--limit", type=int, default=20)
    session_search.add_argument("--all-projects", action="store_true", help="Search metadata across projects")
    session_search.add_argument("--content", action="store_true", help="Search redacted content in this project only")
    session_handoff = sessions_sub.add_parser("handoff", help="Preview a local handoff from one selected session")
    session_handoff.add_argument("--client", choices=("harness", "codex", "opencode", "pi"), required=True)
    session_handoff.add_argument("--id", required=True)
    session_handoff.add_argument("--repo", default=".")
    session_handoff.add_argument("--task", required=True, help="The current task this historical context may inform")
    session_import = sessions_sub.add_parser("import", help="Review and prepare one plan from a selected session")
    session_import.add_argument("--client", choices=("harness", "codex", "opencode", "pi"), required=True)
    session_import.add_argument("--id", required=True)
    session_import.add_argument("--repo", required=True, help="Explicit current Git project")
    session_import.add_argument("--task", required=True, help="The current task this historical context may inform")
    session_import.add_argument("--profile", help="Vanguard planner profile")
    bundle_export = sessions_sub.add_parser("bundle-export", help="Export a portable local session handoff")
    bundle_export.add_argument("--client", choices=("harness", "codex", "opencode", "pi"), required=True)
    bundle_export.add_argument("--id", required=True)
    bundle_export.add_argument("--repo", required=True)
    bundle_export.add_argument("--out", required=True)
    bundle_inspect = sessions_sub.add_parser("bundle-inspect", help="Inspect a portable handoff")
    bundle_inspect.add_argument("file")
    bundle_import = sessions_sub.add_parser("bundle-import", help="Review and prepare a plan from a handoff")
    bundle_import.add_argument("file")
    bundle_import.add_argument("--repo", required=True)
    bundle_import.add_argument("--task", required=True)
    bundle_import.add_argument("--profile")
    worker = sub.add_parser("worker-run", help=argparse.SUPPRESS)
    worker.add_argument("job_dir")
    v = sub.add_parser("validate", help="Validate a task plan without executing commands")
    v.add_argument("plan")
    approve_parser = sub.add_parser("approve", help="Issue a short-lived human approval token for a prepared task")
    approve_parser.add_argument("task_id")
    approve_parser.add_argument("--ttl", type=int, default=approvals.DEFAULT_TTL,
                               help="Token lifetime in seconds (30..3600)")
    intake = sub.add_parser("formalize", help="Check a request locally without planning or saving a job")
    intake.add_argument("--request-file", required=True, help="UTF-8 request")
    intake.add_argument("--kind", choices=("task", "research"), default="task")
    intake.add_argument("--answers-file", help="UTF-8 JSON object keyed by question ID")
    intake.add_argument("--format", choices=("json", "xml"), default="json")
    knowledge = sub.add_parser("knowledge", help="Export and inspect agent-oriented XML knowledge")
    knowledge_actions = knowledge.add_subparsers(dest="knowledge_action", required=True)
    export = knowledge_actions.add_parser("export", help="Convert one UTF-8 Markdown file to XML")
    export.add_argument("--input", required=True)
    export.add_argument("--id", required=True)
    export.add_argument("--output", help="New output file, or stdout when omitted")
    export.add_argument("--routing", help="Optional UTF-8 JSON specification routing")
    export.add_argument("--task-id", action="append", default=[], help="Valid task ID for routing")
    for action in ("validate", "select", "index"):
        operation = knowledge_actions.add_parser(action)
        operation.add_argument("--input", required=True)
        if action == "select":
            operation.add_argument("--task", required=True)
    read = knowledge_actions.add_parser("read", help="Read individual sections by ID")
    read.add_argument("--input", required=True)
    read.add_argument("--section", action="append", required=True, help="Section ID; repeat to read more")
    find = knowledge_actions.add_parser("find", help="Find documents by path or ID in a catalog")
    find.add_argument("--catalog", required=True)
    find.add_argument("--query", required=True)
    find.add_argument("--limit", type=int, default=10)
    for action in ("build", "check"):
        operation = knowledge_actions.add_parser(action)
        operation.add_argument("--source", required=True)
        operation.add_argument("--output", required=True)
    trace = knowledge_actions.add_parser("trace", help="Trace Markdown requirements, Python and pytest")
    trace.add_argument("--source", required=True)
    trace.add_argument("--query")
    trace.add_argument("--revision")
    impact = knowledge_actions.add_parser("impact", help="Explain potential change impact")
    impact.add_argument("--source", required=True)
    impact.add_argument("--query", required=True)
    impact.add_argument("--revision")
    impact.add_argument("--limit", type=int, default=100)
    context_view = knowledge_actions.add_parser("context", help="Pack local impact data into UTF-8 bytes")
    context_view.add_argument("--source", required=True)
    context_view.add_argument("--query", required=True)
    context_view.add_argument("--revision")
    context_view.add_argument("--budget", type=int, required=True)
    practice = knowledge_actions.add_parser("practices", help="List guidance for selected skills")
    practice.add_argument("--skill", action="append", required=True)
    goal = sub.add_parser("goal", help="Create or inspect a client-independent Vanguard goal")
    goal_actions = goal.add_subparsers(dest="goal_action", required=True)
    goal_start = goal_actions.add_parser("start", help="Save a goal before routing a request")
    goal_start.add_argument("--repo", required=True)
    goal_start.add_argument("--request-file", required=True)
    goal_show = goal_actions.add_parser("show", help="Read a goal in its project")
    goal_show.add_argument("id")
    goal_show.add_argument("--repo", required=True)
    goal_report = goal_actions.add_parser("report", help="Record a client-reported result")
    goal_report.add_argument("id")
    goal_report.add_argument("--repo", required=True)
    goal_report.add_argument("--report-file", required=True, help="JSON with status, success_criteria and evidence")
    goal_exec = goal_actions.add_parser("exec", help="Save a goal and hand the request to any CLI")
    goal_exec.add_argument("--repo", required=True)
    goal_exec.add_argument("--request-file", required=True)
    goal_exec.add_argument("--stdin-prompt", action="store_true", help="Send request and goal context on stdin")
    goal_exec.add_argument("argv", nargs=argparse.REMAINDER, help="Client command after --")
    plan = sub.add_parser("plan", help="Draft and validate a JSON plan; does not execute it")
    plan.add_argument("--request-file")
    plan.add_argument("--repo", required=True)
    plan.add_argument("--out")
    plan.add_argument("--goal-id", help="Reuse a matching goal created by the goal command")
    plan.add_argument("--mode", choices=("write", "audit"), default="write")
    capabilities = sub.add_parser("capabilities", help="Report safe capability knowledge for a selected route")
    capabilities.add_argument("--profile", required=True)
    capabilities.add_argument("--json", action="store_true")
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
            r.add_argument("--answers-file", help="UTF-8 JSON object keyed by pending requirement IDs")
        r.add_argument("--workers", type=int)
        r.add_argument("--max-turns", type=int)
        r.add_argument("--max-sessions", type=int, help="Fresh contexts per invocation; then pause durably")
        r.add_argument("--context-tokens", type=int, help="Cap context budget; LM Studio loaded limit also applies")
        r.add_argument("--progress", action="store_true", help="Print task/tool/context progress to stderr")
        r.add_argument("--dry-run", action="store_true",
                       help="Print resolved checks, paths and environment without executing")
    project_view = sub.add_parser("project-view", help="Show shared local project tasks and leases")
    project_view.add_argument("--repo", required=True)
    coordination_diagnose = sub.add_parser(
        "coordination-diagnose", help="Inspect the project coordination registry without modifying it")
    coordination_diagnose.add_argument("--repo", required=True)
    coordination_recover = sub.add_parser(
        "coordination-recover", help="Archive the registry and remove proven-dead owners")
    coordination_recover.add_argument("--repo", required=True)
    coordination_recover.add_argument("--expected-sha256", required=True)
    coordination_recover.add_argument("--approve", action="store_true")
    project_events = sub.add_parser("project-events", help="Read the local project event feed")
    project_events.add_argument("--repo", required=True)
    project_events.add_argument("--cursor")
    project_events.add_argument("--limit", type=int, default=50)
    project_integrate = sub.add_parser("project-integrate", help="Verify completed runs in a new local worktree")
    project_integrate.add_argument("--repo", required=True)
    project_integrate.add_argument("--runs", nargs="+", required=True)
    project_integrate.add_argument("--timeout", type=int, default=120)
    s = sub.add_parser("status")
    s.add_argument("run_dir")
    log = sub.add_parser("check-log", help="Read a bounded window of a saved check log")
    log.add_argument("run_dir")
    log.add_argument("ref")
    log.add_argument("--start-line", type=int, default=1)
    log.add_argument("--line-count", type=int, default=120)
    steer = sub.add_parser("steer", help="Queue a clarification for a running built-in worker")
    steer.add_argument("run_dir")
    steer.add_argument("--task", required=True)
    message = steer.add_mutually_exclusive_group(required=True)
    message.add_argument("--message")
    message.add_argument("--message-file", help="Read UTF-8 clarification from a file")
    monitor = sub.add_parser("monitor", help="Emit project run heartbeats as JSON lines")
    monitor.add_argument("--repo", required=True)
    monitor.add_argument("--runs-root")
    monitor.add_argument("--interval", type=int, default=10)
    monitor.add_argument("--count", type=int, default=1, help="Number of heartbeats, 0 to watch continuously")
    monitor.add_argument("--refresh-learning", action="store_true", help="Refresh review-only learning proposals")
    monitor_mode = monitor.add_mutually_exclusive_group()
    monitor_mode.add_argument("--decisions-only", action="store_true", help="Emit only new states needing attention")
    monitor_mode.add_argument("--alerts-only", action="store_true", help="Emit raised and cleared local alerts")
    stop = sub.add_parser("stop", help="Request a cooperative stop at the next safe boundary")
    stop.add_argument("run_dir")
    project_eval = sub.add_parser("project-eval", help="Run a trusted project regression suite")
    project_eval.add_argument("--repo", required=True)
    project_eval.add_argument("--manifest", required=True, help="Relative path in the project")
    project_eval.add_argument("--timeout", type=int, default=120)
    gates = sub.add_parser("quality-check", help="Run configured change-aware quality gates")
    gates.add_argument("--repo", required=True)
    gates.add_argument("--policy", required=True, help="Trusted TOML configuration file")
    gates.add_argument("--base", default="HEAD", help="Git revision used as the baseline")
    gates.add_argument("--timeout", type=int, default=300, help="Seconds per command")
    audit = sub.add_parser("code-audit", help="Find Python duplication and unused private candidates")
    audit.add_argument("--repo", required=True)
    docs_check_parser = sub.add_parser("docs-check", help="Check local Markdown links")
    docs_check_parser.add_argument("--repo", required=True)
    health = sub.add_parser("health-check", help="Check a loopback HTTP service")
    health.add_argument("url")
    health.add_argument("--status", type=int, default=200)
    health.add_argument("--text")
    health.add_argument("--timeout", type=float, default=5)
    templates = sub.add_parser("templates", help="List or show reusable task requests")
    templates_sub = templates.add_subparsers(dest="template_action", required=True)
    templates_sub.add_parser("list")
    templates_show = templates_sub.add_parser("show")
    templates_show.add_argument("name")
    quality = sub.add_parser("quality-evaluate", help="Evaluate a local artifact with a fail-closed rubric")
    quality.add_argument("manifest", help="Local quality manifest JSON")
    quality.add_argument("evaluator_json", help="Local evaluator response JSON")
    evidence = sub.add_parser("evidence", help="Show metadata-only evaluation evidence for a run")
    evidence.add_argument("run_dir")
    evidence.add_argument("--task")
    evidence.add_argument("--attempt", type=int)
    for name in ("outcomes", "scorecard"):
        summary = sub.add_parser(name, help="Show verified run outcomes" if name == "outcomes"
                                 else "Show run outcome, latency and usage scorecard")
        summary.add_argument("run_dir")
        summary.add_argument("--json", action="store_true", help="Emit safe structured JSON")
    release = sub.add_parser(
        "release-status", help="Show compact run evidence and pending controller gates")
    release.add_argument("run_dir")
    replay = sub.add_parser("evidence-replay", help="Run one safe, read-only diagnostic check")
    replay.add_argument("run_dir")
    replay.add_argument("check", choices=SAFE_CHECKS)
    u = sub.add_parser("usage", help="Summarize observed worker calls and API usage; no model call")
    u.add_argument("run_dir")
    trace = sub.add_parser("trace", help="Export local dispatch traces or cost by step")
    trace.add_argument("run_dir")
    trace.add_argument("--format", choices=("summary", "otlp"), default="summary")
    provenance = sub.add_parser("provenance", help="Inspect saved model and environment provenance")
    provenance.add_argument("run_dir")
    budget = sub.add_parser("budget-report", help="Inspect observed run and role budgets")
    budget.add_argument("run_dir")
    review = sub.add_parser("step-review", help="Store and read local comments on dispatch steps")
    review_sub = review.add_subparsers(dest="review_action", required=True)
    review_add = review_sub.add_parser("add")
    review_add.add_argument("run_dir")
    review_add.add_argument("--step", required=True)
    review_add.add_argument("--author", required=True)
    review_add.add_argument("--comment", required=True)
    review_list = review_sub.add_parser("list")
    review_list.add_argument("run_dir")
    review_export = review_sub.add_parser("export")
    review_export.add_argument("run_dir")
    review_export.add_argument("--out", required=True)
    review_inspect = review_sub.add_parser("inspect")
    review_inspect.add_argument("file")
    feedback = sub.add_parser("review-feedback", help="Preview or promote a review to local project memory")
    feedback_sub = feedback.add_subparsers(dest="feedback_action", required=True)
    for action in ("preview", "promote"):
        command_parser = feedback_sub.add_parser(action)
        command_parser.add_argument("--repo", required=True)
        command_parser.add_argument("--run-dir", required=True)
        command_parser.add_argument("--review", required=True)
        if action == "promote":
            command_parser.add_argument("--sha256", required=True, help="Digest from the reviewed preview")
    comparison = sub.add_parser("compare-runs", help="Compare saved run outcomes without invoking models")
    evals = sub.add_parser(
        "eval-set", help="Run deterministic controller regression evals; no model call",
    )
    sub.add_parser("red-team", help="Run offline adversarial scope and approval fixtures")
    evals.add_argument("cases", nargs="*", help="Case IDs to run (default: all)")
    comparison.add_argument("run_dirs", nargs="+")
    comparison.add_argument("--format", choices=("json", "html"), default="json")
    diff_review = sub.add_parser("diff-review", help="Find advisory risks in changed lines")
    diff_review.add_argument("--repo", required=True)
    diff_review.add_argument("--base", default="HEAD")
    migration = sub.add_parser("migration-rehearsal", help="Test SQLite up/down SQL on an in-memory copy")
    migration.add_argument("--database", required=True)
    migration.add_argument("--up", required=True, help="UTF-8 forward SQL file")
    migration.add_argument("--down", required=True, help="UTF-8 rollback SQL file")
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
    learn_outcomes = learn_sub.add_parser("outcomes", help="Show recorded project outcomes")
    learn_outcomes.add_argument("--repo", required=True)
    learn_compare = learn_sub.add_parser("compare", help="Compare frozen evidence offline")
    learn_compare.add_argument("--repo", required=True)
    learn_compare.add_argument("--manifest", type=Path, required=True)
    learn_propose = learn_sub.add_parser("propose", help="Create a route or workflow proposal from eligible evidence")
    learn_propose.add_argument("--repo", required=True)
    learn_propose.add_argument("--manifest", type=Path, required=True)
    learn_propose.add_argument("--scope", choices=("route", "workflow"), required=True)
    learn_propose.add_argument("--acceptance", required=True)
    learn_propose.add_argument("--rollback", required=True)
    proposal_review = learn_sub.add_parser("review-proposal", help="Record a human decision on an exact proposal")
    proposal_review.add_argument("--repo", required=True)
    proposal_review.add_argument("--manifest", type=Path, required=True)
    proposal_review.add_argument("--proposal-sha256", required=True)
    proposal_review.add_argument("--evidence-sha256", required=True)
    proposal_review.add_argument("--decision", choices=("approve", "reject"), required=True)
    learn_review = learn_sub.add_parser("review", help="Approve or reject one repeated-signal lesson")
    learn_review.add_argument("--repo", required=True)
    learn_review.add_argument("--proposal", required=True)
    learn_review.add_argument("--decision", choices=("approve", "reject"), required=True)
    h = sub.add_parser("honcho-sync", help="Upload an explicit memory export to Honcho")
    h.add_argument("export_file")
    h.add_argument("--session", required=True)
    research = sub.add_parser("research", help="Create and maintain durable research workspaces")
    research_sub = research.add_subparsers(dest="research_command", required=True)
    research_web = research_sub.add_parser("web", help="Search and read public sources with optional browsers")
    research_web.add_argument("--repo", default=".")
    web_sub = research_web.add_subparsers(dest="web_command", required=True)
    web_install = web_sub.add_parser("install", help="Install the pinned Blood Browser release")
    web_install.add_argument("--scope", choices=("project", "user"), default="project")
    web_sub.add_parser("doctor", help="Report available research browser dependencies")
    web_search = web_sub.add_parser("search", help="Search the web or scholarly indexes")
    web_search.add_argument("--query", required=True)
    web_search.add_argument("--backend", choices=("auto", "blood", "edge", "http"), default="auto")
    web_search.add_argument("--provider", choices=("web", "duckduckgo", "wikipedia", "openalex", "crossref"),
                            default="web")
    web_search.add_argument("--limit", type=int, default=10)
    web_read = web_sub.add_parser("read", help="Read a public page")
    web_read.add_argument("--url", required=True)
    web_read.add_argument("--backend", choices=("auto", "blood", "edge", "http"), default="auto")
    web_read.add_argument("--max-chars", type=int, default=12000)
    web_crawl = web_sub.add_parser("crawl", help="Read a bounded set of public pages")
    web_crawl.add_argument("--url", action="append", required=True)
    web_crawl.add_argument("--backend", choices=("auto", "blood", "edge", "http"), default="auto")
    web_crawl.add_argument("--limit", type=int, default=10)
    web_crawl.add_argument("--depth", type=int, default=0)
    perspective = research_sub.add_parser("perspective", help="Build a local report for review")
    perspective.add_argument("--repo", required=True)
    perspective.add_argument("--input", required=True)
    perspective.add_argument("--enable", action="store_true")
    perspective.add_argument("--promote", action="store_true")
    research_init = research_sub.add_parser("init", help="Create a project-local research workspace")
    research_init.add_argument("--repo", required=True)
    research_init.add_argument("--slug", required=True)
    research_init.add_argument("--question", required=True)
    research_init.add_argument("--goal-id", help="Reuse a matching saved goal")
    research_state = research_sub.add_parser("status", help="Show a research workspace checkpoint")
    research_state.add_argument("--workspace", required=True)
    research_validate = research_sub.add_parser("validate", help="Validate source and claim provenance")
    research_validate.add_argument("--workspace", required=True)
    research_export = research_sub.add_parser("export-xml", help="Export selected claims with their source evidence")
    research_export.add_argument("--workspace", required=True)
    research_export.add_argument("--claim", action="append", default=[], help="Claim ID; repeat to select multiple")
    research_export.add_argument("--output", help="New output file, or stdout when omitted")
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
    webqa = sub.add_parser("webqa", help="Check local web UI with bounded Playwright scenarios")
    webqa_actions = webqa.add_subparsers(dest="action", required=True)
    webqa_run = webqa_actions.add_parser("run", allow_abbrev=False)
    webqa_run.add_argument("manifest")
    webqa_run.add_argument("--runtime", default="integrations/webqa",
                           help="Directory containing the local Playwright and axe dependencies")
    webqa_run.add_argument("--format", choices=("json", "markdown"), default="json")
    webqa_run.add_argument("--output", help="New report file, never overwritten")

    skills_parser = sub.add_parser("skills", help="List, validate and install portable agent skills")
    skills_sub = skills_parser.add_subparsers(dest="skills_command", required=True)
    for action in ("audit", "gate"):
        audit = skills_sub.add_parser(action, help="Audit skill bundles before use")
        audit.add_argument("--root", default=str(paths.skills_dir()))
        audit.add_argument("--skill", action="append", dest="skills", default=None)
        if action == "audit":
            audit.add_argument("--strict", action="store_true")
        audit.add_argument("--format", choices=("json", "text"), default="json")
    skills_list = skills_sub.add_parser("list", help="Show the skill catalog and installation state")
    skills_list.add_argument("--source", help="Skill catalog folder (default: installed skills directory)")
    skills_list.add_argument("--home", help="User home for client skill folders (default: current user)")
    skills_validate = skills_sub.add_parser("validate", help="Check SKILL.md front matter and size")
    skills_validate.add_argument("names", nargs="*", help="Skill names to check (default: all)")
    skills_validate.add_argument("--source", help="Skill catalog folder (default: installed skills directory)")
    skills_install = skills_sub.add_parser(
        "install", help="Copy skills into the shared and/or Codex user skill folders without overwriting",
    )
    skills_install.add_argument("names", nargs="*", help="Skill names to install (default: all valid)")
    skills_install.add_argument("--source", help="Skill catalog folder (default: installed skills directory)")
    skills_install.add_argument("--home", help="User home for client skill folders (default: current user)")
    skills_install.add_argument("--client", choices=("agents", "codex", "all"), default="all",
                                help="Target folders: ~/.agents/skills, ~/.codex/skills or both (default)")
    skills_install.add_argument("--replace", action="store_true",
                                help="Replace a different existing copy with the catalog version")
    for command in ("models", "plan", "run", "resume"):
        cmd = sub.choices[command]
        cmd.add_argument("--profile")
        cmd.add_argument("--base-url")
        cmd.add_argument("--model")
        cmd.add_argument("--key-env")
    # Accept --config/--debug after the command too; SUPPRESS keeps the
    # top-level value when the option is omitted.
    for child in sub.choices.values():
        child.add_argument("--config", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
        child.add_argument("--debug", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    return p


def init_command(args):
    explicit = getattr(args, "config", None)
    target = Path(explicit).expanduser().resolve() if explicit else paths.user_config_path()
    if target.exists() and not args.force:
        raise FileExistsError(f"{target} already exists; pass --force to replace it")
    target.parent.mkdir(parents=True, exist_ok=True)
    text = paths.render_initial_config()
    warnings = []
    if not (paths.install_root() / ".tools").is_dir():
        warnings.append("No bundled .tools directory; the default profile is lmstudio.")
    target.write_text(text, encoding="utf-8")
    info = paths.describe(str(target) if explicit else None)
    info["mcp"] = {"available": importlib.util.find_spec("mcp") is not None}
    if not info["mcp"]["available"]:
        warnings.append('The mcp package is missing; install it with: uv tool install "vanguard-harness[clients]"')
    effective, source = paths.resolve_config(None)
    if effective is not None and effective.resolve() != target.resolve():
        warnings.append(f"{effective} ({source}) takes precedence over the new file in this directory.")
    return {"config": str(target), "created": True, "next": "Run `vanguard doctor` to check profiles.",
            "warnings": warnings, "effective_config": str(effective) if effective else None,
            "paths": info}


def paths_command(args):
    info = paths.describe(getattr(args, "config", None))
    info["mcp"] = {"available": importlib.util.find_spec("mcp") is not None}
    if args.format == "text":
        return "\n".join([
            f"install root: {info['install_root']}",
            f"package:      {info['package']}",
            f"config:       {info['config']['path'] or '(none)'} [{info['config']['source']}]",
            f"data root:    {info['data_root']}",
            f"state:        {info['state']}",
            f"skills:       {info['skills']['dir']} ({', '.join(info['skills']['available']) or 'none'})",
            f"mcp:          {'available' if info['mcp']['available'] else 'missing'}",
        ])
    return info


def skills_command(args):
    from . import skills
    if args.skills_command in ("audit", "gate"):
        from .skill_security import audit_skills

        gate = args.skills_command == "gate"
        report = audit_skills(args.root, args.skills, strict=gate or getattr(args, "strict", False))
        code = 2 if (report.status != "pass" if gate else report.status == "blocked") else 0
        return report.as_dict(), code

    source = (Path(args.source).expanduser().resolve() if getattr(args, "source", None)
              else paths.skills_dir())
    home = Path(args.home).expanduser().resolve() if getattr(args, "home", None) else Path.home()
    if args.skills_command == "list":
        entries = skills.catalog(source, home)
        return {"source": str(source), "count": len(entries), "skills": entries}, 0
    if args.skills_command == "validate":
        report = skills.validation_report(source, args.names or None)
        return report, 0 if report["valid"] else 1
    if args.skills_command == "install":
        dirs = skills.client_dirs(home)
        targets = dirs if args.client == "all" else {args.client: dirs[args.client]}
        result = skills.install(source, args.names or None, targets=targets, replace=args.replace)
        result["source"] = str(source)
        blocked = any(status in ("missing", "invalid")
                      for statuses in result["skills"].values() for status in statuses.values())
        return result, 1 if blocked else 0
    raise ValueError("Unknown skills command")


def _finish_intake(job, state, decision, cfg, root, config_path):
    if decision["gaps"]:
        return requirements_intake.waiting(job, decision, config_path)
    repo, options, request = state["repo"], state["options"], state["request"]
    if state["route"] == "plan":
        from .agents import private
        from .launcher import codex_account_status

        out = Path(options["out"])
        if out.exists():
            raise ValueError("Output plan already exists; choose a new path")
        files = [f for f in git(repo, "ls-files").splitlines() if not private(f)]
        selected = profile(argparse.Namespace(**options), cfg)
        authorize_codex(selected, root, codex_account_status)
        plan = make_plan(planner_for(selected, cfg, root, repo), request, files, decision,
                         worker_backend=selected["backend"], skills_root=root / ".agents/skills")
        from .goals import GoalStore

        plan = GoalStore(root / ".vanguard/goals").bind_plan(decision["goal_id"], repo, plan)
        save_json(out, plan)
        result = {"plan": str(out), "goal_id": decision["goal_id"], "tasks": len(plan["tasks"]),
                  "next": "Read the spec, scopes and executable check commands, then run this plan"}
    elif state["route"] == "import":
        from .mcp_server import VanguardMCPService
        service = VanguardMCPService(root, config_file=config_path)
        if job is None:
            result = service.prepare_task(repo, request, options["profile"], goal_id=decision["goal_id"])
        else:
            result = service.prepare_ready(repo, request, options["profile"], None, job, decision)
    elif state["route"] == "research":
        result = init_workspace(repo, options["slug"], request, requirements_spec=decision["spec_block"],
                                goal_id=decision["goal_id"])
        result["goal_id"] = decision["goal_id"]
    else:
        raise ValueError("Unknown requirements intake route")
    requirements_intake.complete(job, state)
    return result


def _start_intake(route, request, repo, options, cfg, root, config_path, goal_id=None):
    job, state, decision = requirements_intake.start(
        root / ".vanguard" / "jobs", route, request, repo, options, goal_id=goal_id)
    if job is not None:
        decision = requirements_intake.collect(job, state, decision)
    return _finish_intake(job, state, decision, cfg, root, config_path)


def _intake_exit(result):
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 75 if result.get("status") == "awaiting_requirements" else 0


def main(argv=None):
    try:
        args = parser().parse_args(argv)
        command = args.command
        if command == "webqa":
            from .webqa import run as run_webqa

            return run_webqa(args)
        if command == "search-code":
            from .agents import private
            from .code_search import relative_path, search_code
            path = relative_path(args.path)
            result = search_code(Path.cwd(), [path + "/"], args.query, path=path,
                                 private=private, mode=args.mode)
            print(json.dumps(result))
            return 0
        if command == "knowledge":
            from .knowledge import index_sections, knowledge_xml, read_knowledge, read_sections, select_sections
            from .knowledge_catalog import build_catalog, find_documents, read_document

            action = args.knowledge_action
            if action == "export":
                routing = json.loads(read_document(args.routing).decode("utf-8")) if args.routing else None
                xml = knowledge_xml(read_document(args.input).decode("utf-8"), args.id, routing, args.task_id)
                if args.output:
                    with Path(args.output).open("xb") as stream:
                        stream.write(xml.encode("utf-8"))
                else:
                    print(xml)
                return 0
            if action in ("validate", "select", "read", "index"):
                document = read_knowledge(read_document(args.input, 4 * 1024 * 1024))
                if action == "validate":
                    result = {key: document[key] for key in ("id", "sha256", "task_ids")}
                elif action == "index":
                    result = index_sections(document)
                elif action == "read":
                    result = read_sections(document, args.section)
                else:
                    result = select_sections(document["text"], document["routing"], args.task, document["task_ids"])
            elif action == "context":
                from .knowledge_catalog import context_catalog

                result = context_catalog(args.source, args.query, budget=args.budget, revision=args.revision)
            elif action == "impact":
                from .knowledge_catalog import impact_catalog

                result = impact_catalog(args.source, args.query, revision=args.revision,
                                        limit=args.limit)
            elif action == "trace":
                from .knowledge_catalog import trace_catalog

                result = trace_catalog(args.source, args.query, revision=args.revision)
            elif action == "practices":
                from .practices import practice_entries

                result = practice_entries(args.skill)
            elif action == "find":
                result = find_documents(read_document(args.catalog, 4 * 1024 * 1024), args.query, args.limit)
            else:
                result = build_catalog(args.source, args.output, check=action == "check")
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if command == "app-config":
            from .app_adapters import VSCodeSettingsAdapter
            from .app_transactions import AppTransactionJournal

            run_root = Path(args.run_root).expanduser()
            adapter = VSCodeSettingsAdapter(run_root)
            target = str((adapter.run_root / args.target).resolve())
            journal = AppTransactionJournal(adapter.run_root / ".vanguard" / "app-transactions.json")
            if args.app_config_action == "inspect":
                result = journal.inspect(adapter=adapter, target=target)
            else:
                operation = getattr(journal, args.app_config_action)
                kwargs = {"operation_id": args.operation_id, "adapter": adapter, "target": target}
                if args.app_config_action == "apply":
                    kwargs["value"] = args.value
                result = operation(**kwargs)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 1 if result.get("status") == "conflict" else 0
        if command == "red-team":
            from .red_team import run_red_team

            result = run_red_team()
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["ok"] else 1
        if command == "goal":
            from .goals import GoalStore
            from .requirements_formalizer import formalize

            _, root = config(args)
            repo = Path(args.repo).expanduser().resolve()
            if not repo.is_dir():
                raise ValueError("Goal project must be an existing directory")
            store = GoalStore(root / ".vanguard/goals")
            if args.goal_action == "exec":
                argv = args.argv[1:] if args.argv[:1] == ["--"] else args.argv
                if not argv:
                    raise ValueError("Supply the client command after --")
                decision = formalize(read_bounded(args.request_file))
                goal = store.create(repo, decision["objective"])
                context = (f"Vanguard goal_id {goal['id']} is saved. Keep it active until acceptance checks pass. "
                           "Report the result and evidence with vanguard_goal_report.")
                env = {**os.environ, "VANGUARD_GOAL_ID": goal["id"],
                       "VANGUARD_GOAL_FILE": str(store._path(goal["id"])), "VANGUARD_GOAL_CONTEXT": context}
                print(f"Vanguard goal {goal['id']}", file=sys.stderr, flush=True)
                try:
                    payload = decision["objective"] + "\n\n" + context if args.stdin_prompt else None
                    return subprocess.run(argv, cwd=repo, env=env, input=payload, text=True, check=False).returncode
                finally:
                    store.finish_handoff(goal["id"], repo)
            if args.goal_action == "start":
                decision = formalize(read_bounded(args.request_file))
                result = store.create(repo, decision["objective"])
            elif args.goal_action == "report":
                report = json.loads(read_bounded(args.report_file))
                if not isinstance(report, dict) or set(report) != {"status", "success_criteria", "evidence"}:
                    raise ValueError("Expected status, success_criteria and evidence in the report")
                result = store.report(args.id, repo, report["status"], report["success_criteria"], report["evidence"])
            else:
                result = store.get(args.id, repo)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if command == "formalize":
            from .requirements_formalizer import formalize

            answers = {}
            if args.answers_file:
                answers = json.loads(read_bounded(args.answers_file))
                if not isinstance(answers, dict):
                    raise ValueError("Expected an object keyed by question ID")
            result = formalize(read_bounded(args.request_file), kind=args.kind, answers=answers)
            if args.format == "xml":
                from .xml_context import intake_xml

                print(intake_xml(result))
            else:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            return 2 if result["gaps"] or result["answer_errors"] else 0
        if command == "templates":
            from .task_templates import templates

            entries = templates()
            if args.template_action == "show" and args.name not in entries:
                raise ValueError(f"Unknown task template: {args.name}")
            result = entries[args.name] if args.template_action == "show" else {
                key: value["title"] for key, value in entries.items()}
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if command in ("code-audit", "docs-check", "health-check"):
            from .project_inspection import code_audit, docs_check, health_check

            if command == "code-audit":
                result, ok = code_audit(args.repo), True
            elif command == "docs-check":
                result = docs_check(args.repo)
                ok = not result["broken_links"]
            else:
                result = health_check(args.url, args.status, args.text, args.timeout)
                ok = result["ok"]
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if ok else 1
        if command == "client-info":
            from .client_identity import detect_client

            print(json.dumps(detect_client(), ensure_ascii=False, indent=2))
            return 0
        if command == "quality-check":
            import tomllib

            from .quality_gates import baseline_runner, evaluate_gates

            if not 1 <= args.timeout <= 86400:
                raise ValueError("Timeout must be 1..86400 seconds")
            directory = Path(args.repo).resolve()
            base = git(directory, "rev-parse", "--verify", "--end-of-options", f"{args.base}^{{commit}}")
            with Path(args.policy).open("rb") as stream:
                settings = tomllib.load(stream).get("quality", {}).get("gates", {})

            def execute(argv, cwd):
                try:
                    return run(argv, cwd, args.timeout, inherit_env=False, output_limit=8 * 1024 * 1024)
                except OSError as error:
                    return {"code": 127, "output": f"Unable to start check: {error}", "timeout": False}

            with baseline_runner(directory, base, execute) as baseline:
                result = evaluate_gates(directory, base, settings, lambda argv, index: execute(argv, directory), baseline)
            print(json.dumps({"base": base, **result}, ensure_ascii=False, indent=2))
            return 0 if result["ok"] else 1
        if command == "project-eval":
            from .quality import load_evals

            if not 1 <= args.timeout <= 86400:
                raise ValueError("Timeout must be 1..86400 seconds")
            cases = load_evals(args.repo, args.manifest)
            results = []
            for case in cases:
                outcome = run(case["argv"], Path(args.repo).resolve(), args.timeout)
                results.append({"id": case["id"], "kind": case["kind"], "code": outcome["code"],
                                "timeout": outcome["timeout"], "seconds": outcome["seconds"]})
            print(json.dumps({"ok": all(row["code"] == 0 for row in results), "cases": results}, indent=2))
            return 0 if all(row["code"] == 0 for row in results) else 1
        if command == "stop":
            from .budget import request_stop

            directory = Path(args.run_dir).resolve()
            state = json.loads((directory / "state.json").read_text(encoding="utf-8-sig"))
            if state.get("status") != "running":
                raise ValueError("Only a running task can be stopped")
            print(json.dumps(request_stop(directory), indent=2))
            return 0
        if command in ("verify-citations", "revise-plan"):
            from .plan_revision import bind_revision_goal, read_document, revise_plan

            if command == "verify-citations":
                from .citations import verify_citations

                result = verify_citations(args.repo, args.revision, read_document(args.file),
                                          read_document(args.claims) if args.claims else None)
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return 0 if result["ok"] else 1
            parent = read_document(args.parent)
            revised = revise_plan(parent, read_document(args.candidate), args.reason, args.evidence)
            if (parent.get("goal") or {}).get("id"):
                from .goals import GoalStore

                if Path(args.out).exists():
                    raise ValueError("Output plan already exists; choose a new path")
                _, root = config(args)
                revised = bind_revision_goal(parent, revised, GoalStore(root / ".vanguard/goals"))
            with Path(args.out).open("x", encoding="utf-8") as output:
                json.dump(revised, output, ensure_ascii=False, indent=2)
                output.write("\n")
            print(json.dumps({"status": "needs-review", "plan": str(Path(args.out).resolve())}, indent=2))
            return 0
        if command == "skills":
            result, code = skills_command(args)
            if args.skills_command in ("audit", "gate") and args.format == "text":
                print(f"status: {result['status']}")
                for skill in result["skills"]:
                    print(f"{skill['status']:7} {skill['name']} ({len(skill['findings'])} findings)")
                    for finding in skill["findings"]:
                        print(f"  {finding['path']}:{finding['line']} {finding['severity']} "
                              f"{finding['category']}: {finding['message']}")
            else:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            return code
        if command == "eval-set":
            from .eval_set import run_eval_set

            result = run_eval_set(args.cases or None)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["ok"] else 1
        if command == "paths":
            resolved = paths_command(args)
            print(resolved if isinstance(resolved, str)
                  else json.dumps(resolved, ensure_ascii=False, indent=2))
            return 0
        if command == "init":
            print(json.dumps(init_command(args), ensure_ascii=False, indent=2))
            return 0
        if command == "update":
            from .update import run_update

            result = run_update(repository=args.repository, check_only=args.check,
                                dry_run=args.dry_run)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["status"] in ("up-to-date", "update-available", "updated",
                                             "planned") else 1
        if command == "analyze":
            from .analyzer import analyze_project, render_report

            print(render_report(analyze_project(args.repo), args.format), end="")
            return 0
        if command == "context":
            from .prompt_context import render_capsule

            print(render_capsule(args.repo, args.format), end="")
            return 0
        if command == "connect" and args.client != "check":
            if sum(bool(getattr(args, name, False)) for name in ("auto_route", "auto_context", "auto_goal")) > 1:
                raise ValueError("Choose only one connection operation")
            if args.auto_goal:
                from .auto_goal import configure_adapter

                if args.repo is None:
                    raise ValueError("Pass --repo explicitly with --auto-goal")
                _, root = config(args)
                result = configure_adapter(args.client, args.repo, root / ".vanguard/goals",
                                           args.auto_context_operation or "preview")
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return int(result["status"] == "unknown")
            if args.auto_context:
                from .auto_context import configure_adapter

                if args.repo is None:
                    raise ValueError("Pass --repo explicitly with --auto-context")
                result = configure_adapter(args.client, args.repo, args.auto_context_operation or "preview")
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return int(result["status"] == "unknown")
            if args.repo is not None or args.auto_context_operation:
                raise ValueError("--repo and adapter operations require --auto-context or --auto-goal")
        if command == "document":
            from .documents import generate_document
            result = generate_document(args.input, args.output, args.format, args.font, args.fetch)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if command == "reconcile":
            from .reconciliation import reconcile

            result = reconcile(args.run_dir)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return {"safe_to_continue": 0, "human_review": 1, "blocked": 2}[result["decision"]]
        if command == "toolchain-fingerprint":
            from .check_execution import verified_toolchain
            result = verified_toolchain([sys.executable])
            if result is None:
                raise ValueError("The current Python toolchain cannot be fingerprinted safely")
            print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
            return 0
        cfg, root = config(args)
        config_path, config_source = paths.resolve_config(getattr(args, "config", None))
        if config_path is not None and not config_path.is_file():
            raise FileNotFoundError(
                f"No harness.toml at {config_path} (from {config_source}). "
                "Run `vanguard init` or pass an existing --config path.")
        if command == "explain-policy":
            from .data_policy import configured_routes, explain_routes

            result = explain_routes(load(args.plan), configured_routes(cfg, args.profile), cfg.get("data_policy"))
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 1 if result["enforcement"] == "blocked" else 0
        if command == "doctor":
            result = doctor(cfg, root, paths.describe(getattr(args, "config", None)))
        elif command == "start":
            from .launcher import menu
            return menu(cfg, root, config_file=str(config_path) if config_path else None)
        elif command == "connect":
            from .client_setup import check_connection, connect_codex, connect_opencode, connect_pi
            default_config = (root / "harness.toml").resolve()
            pinned = (config_path if config_path is not None
                      and config_path.resolve().parent == root.resolve()
                      and config_path.resolve() != default_config else None)
            if args.client == "check":
                result = (check_connection(args.check_client, root, config_file=pinned) if pinned
                          else check_connection(args.check_client, root))
            else:
                connect = {"codex": connect_codex, "opencode": connect_opencode, "pi": connect_pi}[args.client]
                result = connect(root, config_file=pinned) if pinned else connect(root)
                if getattr(args, "auto_route", False):
                    from .codex_routing import install_context_policy, install_routing

                    codex_home = os.environ.get("CODEX_HOME") or Path.home() / ".codex"
                    result["automatic_routing"] = install_routing(codex_home)
                    result["context_policy"] = install_context_policy(codex_home)
        elif command == "approve":
            task_id = args.task_id
            if not approvals.TASK_ID_RE.fullmatch(task_id):
                raise ValueError("Invalid task ID; pass the 12-character Vanguard task ID.")
            job = root / ".vanguard" / "jobs" / task_id
            record = approvals.issue_for_task(root, task_id, args.ttl)
            result = {"task_id": task_id, "approved": True, "expires_at": record["expires_at"],
                      "token": record["token"], "approval_path": str(job / approvals.APPROVAL_FILE),
                      "next": "Call vanguard_run_task or vanguard_resume_task with approved=true before it expires."}
        elif command == "sessions":
            from .client_sessions import (confirmed_handoff_import, handoff_preview, list_sessions,
                                          search_sessions, show_session)
            repo = Path(getattr(args, "repo", None) or ".").expanduser().resolve()
            def prepare_import(payload):
                # Called only after the user has confirmed these exact bytes.
                return _start_intake("import", payload, repo, {"profile": args.profile}, cfg, root, config_path)

            if args.sessions_command.startswith("bundle-"):
                from .session_bundle import export_bundle, import_bundle, inspect_bundle

                if args.sessions_command == "bundle-export":
                    result = export_bundle(args.client, args.id, repo, args.out, harness_root=root)
                elif args.sessions_command == "bundle-inspect":
                    result = inspect_bundle(args.file)
                else:
                    result = import_bundle(args.file, args.task, prepare_import)
                    if result["status"] == "awaiting_requirements":
                        return _intake_exit(result)
                    if result["status"] != "planned":
                        print(json.dumps(result, ensure_ascii=False, indent=2))
                        return 1
            elif args.sessions_command == "list":
                result = list_sessions(args.client, repo, all_projects=args.all_projects,
                                       limit=args.limit, harness_root=root)
                if args.client == "opencode" and result["status"] != "ok":
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                    return 1
            elif args.sessions_command == "show":
                result = show_session(args.client, args.id, repo, harness_root=root)
            elif args.sessions_command == "search":
                if args.content and not args.repo:
                    raise ValueError("Pass --repo explicitly when searching session content")
                result = search_sessions(args.query, repo, client=args.client, content=args.content,
                                         all_projects=args.all_projects, limit=args.limit, harness_root=root)
            elif args.sessions_command == "import":
                result = confirmed_handoff_import(
                    args.client, args.id, repo, args.task, prepare_import, harness_root=root,
                )
                if result["status"] == "awaiting_requirements":
                    return _intake_exit(result)
                if result["status"] != "planned":
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                    return 1 if result["status"] == "interactive-required" else 0
            else:
                result = handoff_preview(args.client, args.id, repo, args.task, harness_root=root)
        elif command == "worker-run":
            from .launcher import execute_prepared_plan
            job_dir = Path(args.job_dir).expanduser().resolve()
            lifecycle = json.loads((job_dir / "lifecycle.json").read_text(encoding="utf-8"))
            if not lifecycle.get("backend"):
                raise ValueError("Saved plan has no worker profile. Prepare it again with an explicit profile.")
            if config_path is None:
                raise ValueError("No harness.toml found; run `vanguard init` before starting a worker.")
            result = execute_prepared_plan(job_dir, lifecycle["backend"], lifecycle.get("model"),
                                           config_file=config_path, runner=main)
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
            elif selected["backend"] in HTTP_BACKENDS:
                result = client_for(selected, cfg).models()
            else:
                raise ValueError("Model listing requires an OpenAI-compatible API or FCC profile")
        elif command == "capabilities":
            result = capability_report(profile(args, cfg))
        elif command == "plan":
            if args.mode == "audit":
                from .audit_snapshot import create_snapshot
                from .goals import audit_goal

                request = read_bounded(args.request_file) if args.request_file else None
                goal_id = audit_goal(root / ".vanguard/jobs", Path(args.repo).resolve(), request, args.goal_id)
                result = {**create_snapshot(args.repo), "goal_id": goal_id}
            else:
                if not args.request_file or not args.out:
                    raise ValueError("Write planning requires --request-file and --out")
                if Path(args.out).exists():
                    raise ValueError("Output plan already exists; choose a new path")
                options = {key: getattr(args, key) for key in ("profile", "model", "base_url", "key_env")}
                options["out"] = str(Path(args.out).resolve())
                return _intake_exit(_start_intake("plan", read_bounded(args.request_file), args.repo,
                                                  options, cfg, root, config_path, goal_id=args.goal_id))
        elif command in ("run", "resume"):
            from .launcher import codex_account_status

            resume = command == "resume"
            run_dir = Path(args.run_dir).resolve() if args.run_dir else root / ".vanguard/runs" / uuid.uuid4().hex[:12]
            if resume:
                pending = requirements_intake.load_pending(root / ".vanguard" / "jobs", run_dir)
                if pending is not None:
                    if pending["route"] not in ("plan", "research", "import"):
                        raise ValueError("Continue this intake through its original client")
                    if pending.get("completed"):
                        raise ValueError("Требования уже обработаны; повторное планирование не запущено.")
                    if args.dry_run:
                        raise ValueError("--dry-run для ожидающего задания недоступен; план ещё не создан.")
                    jobs = root / ".vanguard/jobs"
                    with requirements_intake.resume_lock(jobs, run_dir.name):
                        pending = requirements_intake.load_pending(jobs, run_dir)
                        if not pending or pending.get("completed"):
                            raise ValueError("Intake already completed")
                        decision = requirements_intake.collect(run_dir, pending, answers_file=args.answers_file)
                        return _intake_exit(_finish_intake(run_dir, pending, decision, cfg, root, config_path))
                if args.answers_file is not None:
                    raise ValueError("--answers-file requires a pending requirements job")
                from .reconciliation import resume_blocker

                blocker = resume_blocker(run_dir)
                if blocker is not None:
                    if blocker["blocker"] in ("dispatch_journal_invalid", "dispatch_requires_reconcile"):
                        raise ValueError(blocker["diagnostic"])
                    print(json.dumps({"status": "blocked", "run_dir": str(run_dir), **blocker}, ensure_ascii=False))
                    return 2
            plan = load(run_dir / "plan.json" if resume else args.plan)
            if plan.get("execution_allowed") is False:
                raise ValueError("Audit snapshots are read-only and cannot be executed")
            repo = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))["repo"] if resume else args.repo
            if getattr(args, "dry_run", False):
                print(json.dumps(dry_run_plan(plan, repo, run_dir, cfg, resume=resume),
                                 ensure_ascii=False, indent=2))
                return 0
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
            from .data_policy import enforce_policy

            enforce_policy(plan, effective_routes, cfg.get("data_policy"))
            runtime["worker_backends"] = {role: route["backend"] for role, route in effective_routes.items()}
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
                elif event == "verification_repair_started":
                    message = f"{tid}: проверка приёмки не прошла, запускаю доработку {fields['repair']}"
                else:
                    message = f"{tid}: {event}"
                print(message, file=sys.stderr, flush=True)
            from .goals import GoalStore
            from .configured_runtime import ConfiguredRuntime

            adapters = (ConfiguredRuntime(cfg["runtime_adapters"], project=str(repo))
                        if cfg.get("runtime_adapters") else None)

            runner = Orchestrator(repo, plan, run_dir, worker=worker,
                                  goal_store=GoalStore(root / ".vanguard/goals"),
                                  max_workers=args.workers if args.workers is not None else cfg.get("max_workers", 1),
                                  timeout=cfg.get("check_timeout", 300), resume=resume,
                                  retry_failed=getattr(args, "retry_failed", False),
                                  skills_root=paths.skills_dir(), runtime=runtime,
                                  on_event=progress if args.progress else None,
                                  coordination_wait_seconds=cfg.get("coordination_wait_seconds", 86400),
                                  coordination_poll_seconds=cfg.get("coordination_poll_seconds", 2),
                                  coordination_lease_seconds=cfg.get("coordination_lease_seconds", 300),
                                  worker_routes=effective_routes, memory_settings=cfg.get("memory"),
                                  web_search_enabled=web_search_settings(cfg).get("enabled", False),
                                  checks_inherit_env=cfg.get("checks", {}).get("inherit_env", False),
                                  checks_redact_output=cfg.get("checks", {}).get("redact_output", True),
                                  check_settings=cfg.get("checks", {}),
                                  budget_settings=cfg.get("execution_budget"),
                                  quality_settings=cfg.get("quality"),
                                  configured_runtime=adapters,
                                  browser_observer=adapters.observe_browser if adapters else None,
                                  auxiliary_router=adapters.router if adapters else None,
                                  memory_path=(root / ".vanguard/memory.sqlite3"
                                               if cfg.get("memory", {}).get("backend") == "honcho" else None))
            result = runner.execute()
            print(json.dumps({"status": result["status"], "run_dir": str(run_dir),
                              "integration_branch": result["integration_branch"],
                              "integration_path": result["integration_path"],
                              "tasks": {k: v["status"] for k, v in result["tasks"].items()}}, ensure_ascii=False, indent=2))
            return 0 if result["status"] == "complete" else 75 if result["status"] == "paused" else 1
        elif command == "project-integrate":
            from .project_integration import integrate_runs

            result = integrate_runs(args.repo, args.runs, args.timeout)
        elif command in ("coordination-diagnose", "coordination-recover"):
            from .coordination import ProjectCoordinator

            coordinator = ProjectCoordinator(root / ".vanguard", args.repo)
            if command == "coordination-diagnose":
                result = coordinator.registry_diagnostic()
            else:
                result = coordinator.recover_registry(args.expected_sha256, approve=args.approve)
        elif command in ("project-view", "project-events"):
            from .project_view import project_events, project_view

            if command == "project-view":
                result = project_view(args.repo, root / ".vanguard/runs")
            else:
                result = project_events(args.repo, args.cursor, args.limit, root / ".vanguard/runs")
        elif command == "status":
            run_path = Path(args.run_dir)
            state_path = run_path / "state.json"
            coordination_path = run_path / "coordination.json"
            if state_path.is_file():
                result = json.loads(state_path.read_text(encoding="utf-8"))
                from .reconciliation import budget_diagnostic, handoff_summary
                result["run_budget_status"] = budget_diagnostic(run_path)
                result["handoffs"] = handoff_summary(run_path, result)
                if coordination_path.is_file():
                    result["coordination"] = json.loads(coordination_path.read_text(encoding="utf-8"))
            elif coordination_path.is_file():
                coordination = json.loads(coordination_path.read_text(encoding="utf-8"))
                result = {"status": coordination.get("status", "unknown"), "coordination": coordination}
            else:
                raise FileNotFoundError(f"Vanguard run not found: {run_path}")
        elif command == "quality-evaluate":
            result = evaluate_quality_files(args.manifest, args.evaluator_json)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return quality_exit_code(result["decision"])
        elif command == "quality-evaluate":
            result = evaluate_quality_files(args.manifest, args.evaluator_json)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return quality_exit_code(result["decision"])
        elif command == "evidence":
            result = evidence_summary(args.run_dir, args.task, args.attempt)
            task_ids = {manifest["task_id"] for manifest in result["manifests"]}
            attempts = {(task_id, attempt): usage for task_id, attempt, usage in
                        _claude_attempts(Path(args.run_dir) / "evidence", task_ids)}
            for manifest in result["manifests"]:
                usage = attempts.get((manifest["task_id"], manifest["attempt"]))
                if usage is not None:
                    manifest["claude_sdk_usage"] = _claude_usage_totals([usage])
        elif command == "outcomes":
            result = outcome_summary(args.run_dir)
        elif command == "scorecard":
            result = scorecard_summary(args.run_dir)
        elif command == "release-status":
            result = release_status(args.run_dir)
        elif command == "evidence-replay":
            result = replay_evidence(args.run_dir, args.check)
        elif command == "usage":
            result = usage_report(args.run_dir)
        elif command == "trace":
            from .traces import trace_report

            report = trace_report(args.run_dir)
            result = report["otlp"] if args.format == "otlp" else {k: v for k, v in report.items() if k != "otlp"}
        elif command == "step-review":
            from .step_review import add_review, export_reviews, inspect_reviews, list_reviews

            if args.review_action == "add":
                result = add_review(args.run_dir, args.step, args.comment, args.author)
            elif args.review_action == "export":
                result = export_reviews(args.run_dir, args.out)
            elif args.review_action == "inspect":
                result = inspect_reviews(args.file)
            else:
                result = {"reviews": list_reviews(args.run_dir)}
        elif command == "budget-report":
            from .budget import budget_report

            result = budget_report(args.run_dir)
        elif command == "provenance":
            from .provenance import provenance_report

            result = provenance_report(args.run_dir)
        elif command == "review-feedback":
            from .review_feedback import preview_feedback, promote_feedback

            if args.feedback_action == "preview":
                result = preview_feedback(args.repo, args.run_dir, args.review)
            else:
                result = promote_feedback(args.repo, args.run_dir, args.review, args.sha256,
                                          root / ".vanguard/memory.sqlite3")
        elif command == "diff-review":
            from .diff_review import review_diff

            result = review_diff(args.repo, args.base)
        elif command == "migration-rehearsal":
            from .migration_rehearsal import MAX_SQL_BYTES, rehearse

            def read_sql(path):
                with Path(path).open("rb") as stream:
                    data = stream.read(MAX_SQL_BYTES + 1)
                if len(data) > MAX_SQL_BYTES:
                    raise ValueError("Migration SQL exceeds size limit")
                return data.decode("utf-8-sig")

            result = rehearse(args.database, read_sql(args.up), read_sql(args.down))
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["passed"] else 1
        elif command == "compare-runs":
            from .run_comparison import compare_runs

            result = compare_runs(args.run_dirs, usage_reader=usage_report)
            if args.format == "html":
                from .comparison_view import render_html

                print(render_html(result))
                return 0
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
        elif command == "check-log":
            from .check_logs import read_log

            result = read_log(args.run_dir, args.ref, args.start_line, args.line_count)
        elif command == "steer":
            from .steering import enqueue

            message = Path(args.message_file).read_text(encoding="utf-8") if args.message_file else args.message
            result = enqueue(args.run_dir, args.task, message)
            result = {"id": result["id"], "at": result["at"], "status": "queued"}
        elif command == "monitor":
            from .monitor import watch

            watch(args.runs_root or root / ".vanguard/runs", args.repo, root / ".vanguard/learning",
                  interval=args.interval, count=args.count, refresh_learning=args.refresh_learning,
                  decisions_only=args.decisions_only,
                  alerts_only=args.alerts_only,
                  emit=lambda line: print(line, flush=True))
            return 0
        elif command == "learn":
            learning_root = root / ".vanguard/learning"
            if args.learn_command == "outcomes":
                from .learning_comparison import outcomes

                result = outcomes(learning_root, args.repo)
            elif args.learn_command == "compare":
                from .learning_comparison import compare

                result = compare(learning_root, args.repo, args.manifest)
            elif args.learn_command == "propose":
                from .learning_proposals import create_proposal

                result = create_proposal(learning_root, args.repo, args.manifest, args.scope,
                                         args.acceptance, args.rollback)
            elif args.learn_command == "review-proposal":
                from .learning_proposals import review_proposal

                result = review_proposal(learning_root, args.repo, args.manifest, args.proposal_sha256,
                                         args.evidence_sha256, args.decision)
            elif args.learn_command == "status":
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
            if args.research_command == "web":
                from . import research_web

                if args.web_command == "install":
                    result = research_web.install(args.repo, args.scope)
                elif args.web_command == "doctor":
                    result = research_web.doctor(args.repo)
                elif args.web_command == "search":
                    result = research_web.search(args.repo, args.query, args.backend, args.provider, args.limit)
                elif args.web_command == "read":
                    result = research_web.compact_page(
                        research_web.read_page(args.repo, args.url, args.backend), args.max_chars)
                else:
                    result = research_web.compact_crawl(
                        research_web.crawl(args.repo, args.url, args.backend, args.limit, args.depth))
            elif args.research_command == "perspective":
                from .philosophical_perspective import run_perspective

                return run_perspective(args.repo, args.input, enable=args.enable, promote=args.promote)
            elif args.research_command == "init":
                from .research import validate_workspace_request

                repo, _ = validate_workspace_request(args.repo, args.slug, args.question)
                return _intake_exit(_start_intake("research", args.question, repo, {"slug": args.slug},
                                                  cfg, root, config_path, goal_id=args.goal_id))
            elif args.research_command == "status":
                result = research_status(args.workspace)
            elif args.research_command == "validate":
                result = validate_research_workspace(args.workspace)
            elif args.research_command == "export-xml":
                from .research_xml import research_xml

                content = research_xml(args.workspace, args.claim)
                if args.output:
                    with Path(args.output).open("xb") as stream:
                        stream.write(content.encode("utf-8"))
                else:
                    print(content)
                return 0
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
        if command == "project-integrate" and result["status"] != "verified":
            return 1
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        if getattr(args, "debug", False) and not isinstance(exc, KeyboardInterrupt):
            traceback.print_exc()
        print(f"Vanguard: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 130 if isinstance(exc, KeyboardInterrupt) else 1


if __name__ == "__main__":
    raise SystemExit(main())
