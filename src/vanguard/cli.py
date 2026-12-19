"""Small CLI: configuration, model planning, execution, evidence and memory."""

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import shutil
import sys
import tomllib
import traceback
import uuid
from pathlib import Path

from . import __version__, paths
from .agents import (ChatClient, CodexClient, CodexWorker, HermesClient, HermesWorker, LocalWorker,
                     hermes_config_preflight, make_plan, read_bounded)
from .contracts import load
from .evaluation_replay import SAFE_CHECKS, replay as replay_evidence, summary as evidence_summary
from .memory import Memory
from .learning import project_learning_dir, refresh_project_learning, review_learning
from .process import CHECK_ENV_ALLOWLIST, git, python_executable, run
from .profiles import authorize_codex, require_resume_profile, resolve_profile, saved_runtime, saved_selection
from .research import checkpoint as research_checkpoint
from .research import init_knowledge_base, init_workspace, propose_kb, status as research_status
from .research import validate_workspace as validate_research_workspace
from .runner import Orchestrator, save_json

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
    return result


def client_for(p, cfg):
    return ChatClient(base_url=p.get("base_url", "http://127.0.0.1:1234/v1"), model=p.get("model"),
                      key_env=p.get("key_env", "LM_STUDIO_API_TOKEN"),
                      timeout=cfg.get("api_timeout", 120), max_tokens=cfg.get("max_tokens", 3072))


def planner_for(selected, cfg, root, cwd):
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
    backend = selected["backend"]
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
    search = web_search_settings(cfg)
    endpoint = search.get("endpoint")
    if search.get("enabled") and "endpoint" not in search:
        endpoint = os.environ.get("OBSCURA_CDP_ENDPOINT")
    return LocalWorker(client_for(selected, cfg),
                       max_turns=max_turns if max_turns is not None else cfg.get("max_turns", 24),
                       max_sessions=max_sessions if max_sessions is not None else continuation.get("max_sessions", 8),
                       context_tokens=(context_tokens if context_tokens is not None
                                       else continuation.get("context_tokens")),
                       web_search_enabled=search.get("enabled", False),
                       web_search_endpoint=endpoint)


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
    return report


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
            "honcho_key_configured": bool(os.environ.get(cfg.get("memory", {}).get("honcho_key_env", ""))),
            "project_skills": skills["available"],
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
    sub.add_parser("doctor", help="Inspect installed tools and the local API; no inference")
    sub.add_parser("models", help="List models exposed by the selected API")
    sub.add_parser("start", help="Open the interactive local-agent launcher")
    document = sub.add_parser("document", help="Generate local documents with LaTeX mathematics")
    document_sub = document.add_subparsers(dest="document_command", required=True)
    onboard = document_sub.add_parser("ink-onboard", help="Extract a local handwriting bank")
    from .handwriting_onboarding.cli import add_commands

    add_commands(onboard)
    render = document_sub.add_parser("render", help="Render structured JSON to new files")
    render.add_argument("input", help="UTF-8 document JSON")
    render.add_argument("--output", required=True, help="Output path without extension")
    render.add_argument("--format", nargs="+", choices=("md", "tex", "pdf", "docx"),
                        default=("tex", "pdf"), help="Formats to generate")
    render.add_argument("--font", help="TrueType font for PDF body text, including a handwriting font")
    render.add_argument("--fetch", action="store_true", help="Allow Tectonic to download missing packages")
    handwriting = document_sub.add_parser("handwriting", help="Render digitized SVG handwriting")
    handwriting.add_argument("input", help="UTF-8 document JSON")
    handwriting.add_argument("--glyphs", required=True, help="SVG glyph bank")
    handwriting.add_argument("--plot", nargs=4, type=float, metavar=("M1", "B1", "M2", "B2"),
                             help="Append a graph for y=M1*x+B1 and y=M2*x+B2")
    handwriting.add_argument("--carnot", nargs=3, type=float, metavar=("HOT", "COLD", "GAMMA"),
                             help="Append an ideal-gas Carnot p-V diagram using kelvin and heat-capacity ratio")
    learn = document_sub.add_parser("ink-style", help="Extract connected writing from annotated lines")
    learn.add_argument("mapping")
    learn.add_argument("--output", required=True)
    learn.add_argument("--fragments", action="store_true", help="Extract aligned short cursive groups")
    learn.add_argument("--phrases", action="store_true", help="Extract adjacent handwritten words")
    learn.add_argument("--thin", type=int, choices=range(4), default=0,
                       help="Limit thinning of broad strokes to 0..3 iterations")
    augment = document_sub.add_parser("ink-augment", help="Generate synthetic handwriting variants")
    augment.add_argument("bank", help="Observed SVG handwriting bank")
    augment.add_argument("--extra-bank", action="append", default=[], help="Additional observed bank")
    augment.add_argument("--output", required=True, help="New compressed .svgz bank")
    augment.add_argument("--variants", type=int, choices=range(1, 11), default=2)
    augment.add_argument("--letters-only", action="store_true",
                         help="Generate up to ten variants per Cyrillic letter")
    augment.add_argument("--letter-reference", action="append", default=[],
                         help="Licensed cursive forms for letter variants")
    augment.add_argument("--letter-print", action="append", default=[],
                         help="Licensed print-like forms for letter variants")
    augment.add_argument("--seed", type=int, default=0)
    reference = document_sub.add_parser("ink-reference", help="Fit licensed reference letters to observed forms")
    reference.add_argument("bank", help="Observed SVG handwriting bank")
    reference.add_argument("manifest", help="JSON manifest of licensed fonts and their licenses")
    reference.add_argument("--extra-bank", action="append", default=[], help="Additional observed bank")
    reference.add_argument("--output", required=True, help="New compressed .svgz bank")
    reference.add_argument("--max-distance", type=float, default=3.5)
    pairs = document_sub.add_parser("ink-pairs", help="Generate Cyrillic letter pairs with optional joins")
    pairs.add_argument("bank", help="Observed SVG handwriting bank")
    pairs.add_argument("--extra-bank", action="append", default=[], help="Additional observed bank")
    pairs.add_argument("--output", required=True, help="New compressed .svgz bank")
    pairs.add_argument("--variants", type=int, choices=range(1, 4), default=1)
    pairs.add_argument("--seed", type=int, default=0)
    phrases = document_sub.add_parser("ink-phrases", help="Generate phrases for a document")
    phrases.add_argument("bank", help="Observed SVG style bank")
    phrases.add_argument("--document", required=True, help="Local document JSON")
    phrases.add_argument("--extra-bank", action="append", default=[], help="Additional observed bank")
    phrases.add_argument("--pair-bank", action="append", default=[], help="Generated letter pairs")
    phrases.add_argument("--output", required=True, help="New compressed .svgz bank")
    phrases.add_argument("--variants", type=int, choices=range(1, 4), default=1)
    phrases.add_argument("--limit", type=int, default=40)
    phrases.add_argument("--seed", type=int, default=0)
    handwriting.add_argument("--fallback-font", help="Local font for missing text characters")
    coverage_parser = document_sub.add_parser("coverage", help="List missing text and math samples")
    coverage_parser.add_argument("input")
    coverage_parser.add_argument("--glyphs", required=True)
    for ink_command in (handwriting, coverage_parser):
        ink_command.add_argument("--style", help="Personal SVG generated with ink-style")
        ink_command.add_argument("--extra-glyphs", action="append", default=[], help="Additional SVG bank")
        ink_command.add_argument("--letter-variants", action="append", default=[],
                                 help="Low-priority synthetic Cyrillic letter bank")
        ink_command.add_argument("--specimen-bank", action="append", default=[],
                                 help="Image-generated synthetic handwriting specimens")
        ink_command.add_argument("--reference-glyphs", action="append", default=[], help="Low-priority licensed letters")
        ink_command.add_argument("--pair-bank", action="append", default=[], help="Generated letter pairs")
    handwriting.add_argument("--output", required=True, help="Output path without extension")
    handwriting.add_argument("--format", nargs="+", choices=("svg", "pdf", "png"), default=("svg", "pdf"))
    handwriting.add_argument("--dpi", type=int, default=144, help="PNG resolution, 72..300 dpi")
    handwriting.add_argument("--seed", type=int, default=0, help="Repeatable variation seed")
    handwriting.add_argument("--size", type=float, default=22, help="Text size in points")
    handwriting.add_argument("--careful-joins", action="store_true",
                             help="Use directional contacts and guard bridges with a style profile")
    handwriting.add_argument("--natural-ink", action="store_true",
                             help="Vary pen motion and ink tone across words and lines")
    care = handwriting.add_mutually_exclusive_group()
    care.add_argument("--mood-map", help="JSON timeline of simulated writing care and energy")
    care.add_argument("--care-level", type=float, help="Fixed writing care, 0 (loose) to 100 (neat)")
    shape = handwriting.add_mutually_exclusive_group()
    shape.add_argument("--roundness", type=float, help="Outline curvature, 0 (angular) to 100 (rounded)")
    shape.add_argument("--shape-map", help="JSON timeline of outline roundness and letter joins")
    handwriting.add_argument("--stroke-bank", help="Synthetic letterform bank generated by ink-stroke-bank")
    handwriting.add_argument("--letterform", choices=("cursive", "print", "mixed"),
                             help="Select synthetic letter construction from the stroke bank")
    handwriting.add_argument("--atlas-bank", action="append", default=[], help="Image-generated atlas SVGZ bank")
    handwriting.add_argument("--atlas-mode", choices=("all", "cursive", "print", "slant", "neutral", "focused", "rushed"),
                             default="all", help="Prefer a source sheet's writing mode")
    handwriting.add_argument("--atlas-slant", type=float, default=0, help="Preferred atlas slant, -25..25 degrees")
    handwriting.add_argument("--atlas-care", type=float, default=.65, help="Preferred simulated care, 0..1")
    handwriting.add_argument("--atlas-weight", type=float, default=1.1, help="Preferred simulated stroke weight, .45..1.8")
    handwriting.add_argument("--atlas-stroke-width", type=float, help="Preferred measured stroke-width proxy, 1..50 px")
    handwriting.add_argument("--atlas-influence", type=float, help="Atlas family prior, 0..1, where both sources exist")
    handwriting.add_argument("--legibility-audit", action="store_true", help="Export word boxes and a visual audit")
    handwriting.add_argument("--fit-analyzers", action="store_true",
                             help="Fit rendered text to slant, stroke and geometric care targets")
    handwriting.add_argument("--slant-map", help="JSON timeline of additional letter slant in degrees")
    handwriting.add_argument("--scan-texture", action="store_true",
                             help="Apply reproducible scan texture to PDF and PNG output")
    handwriting.add_argument("--ink-report", action="store_true",
                             help="Write descriptive raster metrics to an ink report")
    handwriting.add_argument("--pace-variation", type=float, default=.35,
                             help="Bounded variation across lines, 0..1; 0 disables it")
    handwriting.add_argument("--graph-layout", choices=("legacy", "v2"), default="legacy",
                             help="Plot and Carnot diagram layout; v2 avoids label overlap")
    handwriting.add_argument("--formula-layout", choices=("legacy", "v2"), default="legacy",
                             help="Math formula layout; v2 adds clearance between rules and glyphs")
    for name in ("ink-care-scale", "ink-shape-scale", "ink-letterform-sheet"):
        scale = document_sub.add_parser(name, help="Compare handwriting at five levels")
        scale.add_argument("--text", required=True, help="Short sample text, up to 70 characters")
        scale.add_argument("--glyphs", required=True, help="SVG glyph bank")
        scale.add_argument("--style", required=True, help="Personal SVG style profile")
        scale.add_argument("--extra-glyphs", action="append", default=[], help="Additional SVG bank")
        scale.add_argument("--pair-bank", action="append", default=[], help="Generated letter pairs")
        scale.add_argument("--output", required=True, help="New output path without extension")
        scale.add_argument("--seed", type=int, default=0, help="Repeatable variation seed")
        scale.add_argument("--size", type=float, default=24, help="Text size in points")
        scale.add_argument("--dpi", type=int, default=144, help="Preview resolution, 72..300 dpi")
        if name == "ink-letterform-sheet":
            scale.add_argument("--stroke-bank", required=True, help="Synthetic letterform bank")
    shapes = document_sub.add_parser("ink-shape-bank", help="Generate local outline variants")
    shapes.add_argument("source", help="Source SVG or SVGZ bank")
    shapes.add_argument("--output", required=True, help="New SVGZ bank")
    shapes.add_argument("--levels", nargs="+", type=float, default=[0, 50, 100], help="Roundness levels 0..100")
    shapes.add_argument("--per-key", type=int, default=2, help="Maximum source forms per key, 1..8")
    strokes = document_sub.add_parser("ink-stroke-bank", help="Generate synthetic Cyrillic letter constructions")
    strokes.add_argument("source", help="Observed SVG bank for letter proportions")
    strokes.add_argument("--output", required=True, help="New SVGZ bank")
    strokes.add_argument("--variants", type=int, default=2, help="Variants per family and letter, 1..4")
    strokes.add_argument("--seed", type=int, default=0)
    strokes.add_argument("--calibration-bank", help="Reviewed local photo bank for proportion calibration")
    photo = document_sub.add_parser("ink-photo-bank", help="Trace manually labeled regions of a local photo")
    photo.add_argument("image", help="Local photo")
    photo.add_argument("manifest", help="JSON with labeled boxes in rotated image coordinates")
    photo.add_argument("--output", required=True, help="New SVG bank")
    photo.add_argument("--ink", choices=("blue", "dark"), default="blue")
    photo.add_argument("--rotation", type=int, choices=(0, 90, 180, 270), default=0)
    bank_report = document_sub.add_parser("ink-bank-report", help="Measure local glyph geometry and exact repeats")
    bank_report.add_argument("source", help="Local SVG or SVGZ glyph bank")
    atlas = document_sub.add_parser("ink-atlas-build", help="Vectorize generated sheets and build variant banks")
    atlas.add_argument("manifest", help="Local imagegen sheet manifest")
    atlas.add_argument("--output", required=True, help="New local output directory")
    atlas.add_argument("--variants", type=int, default=100, help="Variants per key, 1..100")
    atlas.add_argument("--seed", type=int, default=0)
    atlas_preview = document_sub.add_parser("ink-atlas-preview", help="Review measured atlas variants in a PNG")
    atlas_preview.add_argument("bank", help="Local atlas SVGZ bank")
    atlas_preview.add_argument("--keys", nargs="+", required=True, help="Labels to compare")
    atlas_preview.add_argument("--columns", type=int, default=5, help="Variants per row, 2..8")
    atlas_preview.add_argument("--output", required=True, help="New PNG review sheet")
    atlas_sources = document_sub.add_parser("ink-atlas-sources", help="Export labeled source crops for review")
    atlas_sources.add_argument("manifest", help="Local imagegen sheet manifest")
    atlas_sources.add_argument("--output", required=True, help="New review directory")
    layout_compare = document_sub.add_parser("ink-layout-compare",
                                             help="Compare legacy and v2 graph/formula geometry on a fixture")
    layout_compare.add_argument("fixture", help="JSON fixture with graphs, formulas and optional carnot cases")
    direction = document_sub.add_parser("ink-direction-map", help="Create a smooth slant timeline")
    direction.add_argument("--output", required=True, help="New JSON file")
    direction.add_argument("--base", type=float, default=0, help="Slant offset in degrees, positive right")
    direction.add_argument("--spread", type=float, default=5, help="Maximum variation around base")
    direction.add_argument("--segments", type=int, default=6, help="Number of timeline points, 2..32")
    direction.add_argument("--seed", type=int, default=0, help="Repeatable variation seed")
    scenario = document_sub.add_parser("ink-writing-map", help="Create a synthetic writing scenario timeline")
    scenario.add_argument("--preset", choices=("deliberate", "quick", "variable"), default="variable")
    scenario.add_argument("--seed", type=int, default=0)
    scenario.add_argument("--output", required=True, help="New JSON file for both mood and shape maps")
    state = document_sub.add_parser("ink-state-map", help="Compile simulated writing states into renderer controls")
    state_source = state.add_mutually_exclusive_group()
    state_source.add_argument("--preset", choices=("calm", "focused", "rushed", "tired", "variable"))
    state_source.add_argument("--states", help="Local JSON with explicitly authored state points")
    state.add_argument("--output", required=True, help="New JSON file for mood, shape and direction maps")
    metrics = document_sub.add_parser("ink-metrics", help="Measure visible ink in a local image")
    metrics.add_argument("image", help="Local raster image")
    slant = document_sub.add_parser("ink-slant", help="Estimate slant by ink band in a local scan")
    slant.add_argument("image", help="Local raster image")
    glyphs = document_sub.add_parser("glyph-bank", help="Trace isolated glyph images into an SVG bank")
    glyphs.add_argument("manifest", help="JSON mapping text to cropped glyph images")
    glyphs.add_argument("--scan", help="PDF or image with labeled regions in the manifest")
    sheet = document_sub.add_parser("worksheet", help="Create a handwriting PDF and crop manifest")
    sheet.add_argument("--output", required=True, help="New path without extension")
    glyphs.add_argument("--output", required=True, help="New SVG bank path")
    glyphs.add_argument("--threshold", type=int, default=150, help="Dark stroke threshold from 1 to 254")
    init = sub.add_parser("init", help="Write a user-level harness.toml outside the installation")
    init.add_argument("--force", action="store_true", help="Overwrite an existing configuration file")
    paths_parser = sub.add_parser("paths", help="Print resolved config, state and asset paths")
    paths_parser.add_argument("--format", choices=("text", "json"), default="json")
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
        client_parser.add_argument("--auto-context", action="store_true", help="Manage a project-local hook")
        client_parser.add_argument("--repo", help="Explicit project root for --auto-context")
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
        r.add_argument("--dry-run", action="store_true",
                       help="Print resolved checks, paths and environment without executing")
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
    evidence = sub.add_parser("evidence", help="Show metadata-only evaluation evidence for a run")
    evidence.add_argument("run_dir")
    evidence.add_argument("--task")
    evidence.add_argument("--attempt", type=int)
    replay = sub.add_parser("evidence-replay", help="Run one safe, read-only diagnostic check")
    replay.add_argument("run_dir")
    replay.add_argument("check", choices=SAFE_CHECKS)
    u = sub.add_parser("usage", help="Summarize observed worker calls and API usage; no model call")
    u.add_argument("run_dir")
    comparison = sub.add_parser("compare-runs", help="Compare saved run outcomes without invoking models")
    comparison.add_argument("run_dirs", nargs="+")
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
    skills_parser = sub.add_parser("skills", help="List, validate and install portable agent skills")
    skills_sub = skills_parser.add_subparsers(dest="skills_command", required=True)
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


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        command = args.command
        if command == "skills":
            result, code = skills_command(args)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return code
        if command == "paths":
            resolved = paths_command(args)
            print(resolved if isinstance(resolved, str)
                  else json.dumps(resolved, ensure_ascii=False, indent=2))
            return 0
        if command == "init":
            print(json.dumps(init_command(args), ensure_ascii=False, indent=2))
            return 0
        if command == "analyze":
            from .analyzer import analyze_project, render_report

            print(render_report(analyze_project(args.repo), args.format), end="")
            return 0
        if command == "context":
            from .prompt_context import render_capsule

            print(render_capsule(args.repo, args.format), end="")
            return 0
        if command == "connect" and args.client != "check":
            if args.auto_context:
                from .auto_context import configure_adapter

                if args.repo is None:
                    raise ValueError("Pass --repo explicitly with --auto-context")
                result = configure_adapter(args.client, args.repo, args.auto_context_operation or "preview")
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return int(result["status"] == "unknown")
            if args.repo is not None or args.auto_context_operation:
                raise ValueError("--repo and adapter operations require --auto-context")
        if command == "document":
            if args.document_command == "ink-onboard":
                from .handwriting_onboarding.cli import run

                from . import handwriting as renderer

                return run(args, renderer=renderer)
            elif args.document_command == "ink-style":
                from .ink_style import extract

                result = extract(args.mapping, args.output, args.fragments, args.thin, args.phrases)
            elif args.document_command == "ink-reference":
                from .ink_reference import build_reference

                result = build_reference(args.bank, args.manifest, args.output, args.extra_bank, args.max_distance)
            elif args.document_command == "ink-augment":
                from .ink_augment import augment

                result = augment(args.bank, args.output, args.variants, args.seed, args.extra_bank, args.letters_only,
                                 args.letter_reference, args.letter_print)
            elif args.document_command == "ink-phrases":
                from .ink_phrases_generate import generate_phrases

                result = generate_phrases(args.bank, args.document, args.output, args.variants,
                                         args.seed, args.extra_bank, args.pair_bank, args.limit)
            elif args.document_command == "ink-pairs":
                from .ink_pairs import make_pairs

                result = make_pairs(args.bank, args.output, args.variants, args.seed, args.extra_bank)
            elif args.document_command == "coverage":
                from .documents import parse_document
                from .handwriting import coverage, load_ink_bank
                from .ink_pairs import add_pairs

                bank = load_ink_bank(args.glyphs, args.style, args.extra_glyphs)
                add_pairs(bank, args.pair_bank)
                if args.letter_variants:
                    from .ink_letters import add_letter_variants

                    if not args.style:
                        raise ValueError("--letter-variants requires --style")
                    add_letter_variants(bank, args.letter_variants)
                if args.specimen_bank:
                    from .ink_specimens import add_specimens

                    if not args.style:
                        raise ValueError("--specimen-bank requires --style")
                    add_specimens(bank, args.specimen_bank)
                if args.reference_glyphs:
                    from .ink_reference import add_references

                    if not args.style:
                        raise ValueError("--reference-glyphs requires --style")
                    add_references(bank, args.reference_glyphs)
                result = coverage(parse_document(args.input), bank)
            elif args.document_command == "worksheet":
                from .ink_sheet import worksheet

                result = worksheet(args.output)
            elif args.document_command == "glyph-bank":
                from .glyphs import build_bank

                result = {"glyphs": build_bank(args.manifest, args.output, args.threshold, args.scan)}
            elif args.document_command == "ink-metrics":
                from PIL import Image
                from .ink_scan import ink_metrics

                with Image.open(args.image) as image:
                    result = ink_metrics(image)
            elif args.document_command == "ink-slant":
                from PIL import Image
                from .ink_slant import estimate_slant

                with Image.open(args.image) as image:
                    result = estimate_slant(image)
            elif args.document_command in ("ink-care-scale", "ink-shape-scale", "ink-letterform-sheet"):
                from .ink_care_scale import generate_care_scale

                result = generate_care_scale(args.text, args.glyphs, args.style, args.output,
                                             extra=args.extra_glyphs, pairs=args.pair_bank,
                                             seed=args.seed, size=args.size, dpi=args.dpi,
                                             shape_scale=args.document_command == "ink-shape-scale",
                                             stroke_bank=getattr(args, "stroke_bank", None))
            elif args.document_command == "ink-shape-bank":
                from .ink_shape_bank import generate_shape_bank

                result = generate_shape_bank(args.source, args.output, args.levels, args.per_key)
            elif args.document_command == "ink-photo-bank":
                from .ink_photo import photo_bank

                result = photo_bank(args.image, args.manifest, args.output, ink=args.ink, rotation=args.rotation)
            elif args.document_command == "ink-bank-report":
                from .ink_bank_report import bank_report

                result = bank_report(args.source)
            elif args.document_command == "ink-layout-compare":
                from .ink_graph_v2 import compare_fixtures

                result = compare_fixtures(args.fixture)
            elif args.document_command == "ink-atlas-build":
                from .ink_atlas import build_atlas

                result = build_atlas(args.manifest, args.output, variants=args.variants, seed=args.seed)
            elif args.document_command == "ink-atlas-preview":
                from .ink_atlas import preview_atlas

                result = preview_atlas(args.bank, args.output, args.keys, columns=args.columns)
            elif args.document_command == "ink-atlas-sources":
                from .ink_atlas import preview_sources

                result = preview_sources(args.manifest, args.output)
            elif args.document_command == "ink-stroke-bank":
                from .ink_strokes_bank import generate_stroke_bank

                result = generate_stroke_bank(args.source, args.output, args.variants, args.seed,
                                              args.calibration_bank)
            elif args.document_command == "ink-direction-map":
                from .ink_direction import DirectionMap

                direction = DirectionMap.generated(args.base, args.spread, args.segments, args.seed)
                direction.write(args.output)
                result = direction.as_dict()
            elif args.document_command == "ink-writing-map":
                from .ink_shape import writing_scenario

                result = writing_scenario(args.preset, args.seed)
                with Path(args.output).open("x", encoding="utf-8") as stream:
                    json.dump(result, stream, indent=2)
                    stream.write("\n")
            elif args.document_command == "ink-state-map":
                from .ink_state import state_map, state_preset

                if args.states:
                    source = Path(args.states)
                    if source.stat().st_size > 65536:
                        raise ValueError("State input exceeds 64 KiB")
                    data = json.loads(source.read_text(encoding="utf-8-sig"))
                    points = data.get("points") if isinstance(data, dict) else data
                else:
                    points = state_preset(args.preset or "variable")
                result = state_map(points)
                with Path(args.output).open("x", encoding="utf-8") as stream:
                    json.dump(result, stream, indent=2)
                    stream.write("\n")
            elif args.document_command == "handwriting":
                from .handwriting import generate_handwriting

                result = generate_handwriting(args.input, args.glyphs, args.output, args.format,
                                              args.seed, args.size, args.fallback_font, args.extra_glyphs,
                                              args.style, args.plot, args.dpi, args.pair_bank, args.reference_glyphs, args.carnot,
                                              args.letter_variants, args.pace_variation, careful_joins=args.careful_joins,
                                              **({"specimen_banks": args.specimen_bank} if args.specimen_bank else {}),
                                              **({"natural_ink": True} if args.natural_ink else {}),
                                              **({"slant_map": args.slant_map} if args.slant_map else {}),
                                              **({"roundness": args.roundness} if args.roundness is not None else {}),
                                              **({"shape_map": args.shape_map} if args.shape_map else {}),
                                              **({"stroke_bank": args.stroke_bank} if args.stroke_bank else {}),
                                              **({"letterform": args.letterform} if args.letterform else {}),
                                              **({"legibility_audit": True} if args.legibility_audit else {}),
                                              **({"fit_analyzers": True} if args.fit_analyzers else {}),
                                              **({"atlas_influence": args.atlas_influence}
                                                 if args.atlas_influence is not None else {}),
                                              **({"atlas_banks": args.atlas_bank, "atlas_mode": args.atlas_mode,
                                                  "atlas_slant": args.atlas_slant, "atlas_care": args.atlas_care,
                                                  "atlas_weight": args.atlas_weight,
                                                  "atlas_stroke_width": args.atlas_stroke_width} if args.atlas_bank else {}),
                                                **({"mood_map": args.mood_map} if args.mood_map else {}),
                                                **({"care_level": args.care_level}
                                                   if args.care_level is not None else {}),
                                              **({"scan_texture": True} if args.scan_texture else {}),
                                              **({"ink_report": True} if args.ink_report else {}),
                                              **({"graph_layout": args.graph_layout}
                                                if args.graph_layout != "legacy" else {}),
                                              **({"formula_layout": args.formula_layout}
                                                if args.formula_layout != "legacy" else {}))
            else:
                from .documents import generate_document

                result = generate_document(args.input, args.output, args.format, args.font, args.fetch)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if command == "reconcile":
            from .reconciliation import reconcile

            result = reconcile(args.run_dir)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return {"safe_to_continue": 0, "human_review": 1, "blocked": 2}[result["decision"]]
        cfg, root = config(args)
        config_path, config_source = paths.resolve_config(getattr(args, "config", None))
        if config_path is not None and not config_path.is_file():
            raise FileNotFoundError(
                f"No harness.toml at {config_path} (from {config_source}). "
                "Run `vanguard init` or pass an existing --config path.")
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
        elif command == "sessions":
            from .client_sessions import (confirmed_handoff_import, handoff_preview, list_sessions,
                                          search_sessions, show_session)
            repo = Path(getattr(args, "repo", None) or ".").expanduser().resolve()
            if args.sessions_command == "list":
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
                from .mcp_server import VanguardMCPService

                service = VanguardMCPService(root, config_file=args.config)
                result = confirmed_handoff_import(
                    args.client, args.id, repo, args.task,
                    lambda request: service.prepare_task(str(repo), request, profile=args.profile),
                    harness_root=root,
                )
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
            if selected["backend"] != "local":
                raise ValueError("Model listing requires a local API profile, e.g. --profile lmstudio")
            result = client_for(selected, cfg).models()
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
            if getattr(args, "dry_run", False):
                print(json.dumps(dry_run_plan(plan, repo, run_dir, cfg, resume=resume),
                                 ensure_ascii=False, indent=2))
                return 0
            saved = saved_runtime(run_dir) if resume else {}
            if resume:
                require_resume_profile(saved, args.profile)
            selected = dict(saved_selection(saved)) if resume and not args.profile else profile(args, cfg)
            for field in ("model", "base_url", "key_env"):
                if getattr(args, field):
                    selected[field] = getattr(args, field)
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
            override_route = args.profile or args.base_url or args.model or args.key_env
            effective_routes = routes if saved.get("envelope_routes_version") == 1 and not override_route else None
            if effective_routes is None:
                effective_routes = {}
                for role, route in routes.items():
                    route = selected if override_route else route
                    effective_routes[role] = {**route, "api_timeout": cfg.get("api_timeout", 120)}
            runtime["worker_backends"] = {role: route["backend"] for role, route in effective_routes.items()}
            for role in {task.get("role", "implementer") for task in plan["tasks"]}:
                authorize_codex(effective_routes[role], root, codex_account_status)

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
                    message = f"{tid}: acceptance-check упал; запускаю один ремонтный проход"
                else:
                    message = f"{tid}: {event}"
                print(message, file=sys.stderr, flush=True)
            runner = Orchestrator(repo, plan, run_dir, worker=worker,
                                  max_workers=args.workers if args.workers is not None else cfg.get("max_workers", 1),
                                  timeout=cfg.get("check_timeout", 120), resume=resume,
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
        elif command == "evidence-replay":
            result = replay_evidence(args.run_dir, args.check)
        elif command == "usage":
            result = usage_report(args.run_dir)
        elif command == "compare-runs":
            from .run_comparison import compare_runs

            result = compare_runs(args.run_dirs, usage_reader=usage_report)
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
                  emit=lambda line: print(line, flush=True))
            return 0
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
        if getattr(args, "debug", False) and not isinstance(exc, KeyboardInterrupt):
            traceback.print_exc()
        print(f"Vanguard: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 130 if isinstance(exc, KeyboardInterrupt) else 1


if __name__ == "__main__":
    raise SystemExit(main())
