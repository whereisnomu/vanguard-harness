"""Read-only summaries and safe diagnostic checks for a Vanguard run."""

import json
import subprocess
from pathlib import Path

from .evaluation import is_link
from .process import background_process_kwargs

SAFE_CHECKS = ("git-diff-check", "git-status")


class ReplayError(ValueError):
    """The requested diagnostic cannot be run safely for this run."""


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReplayError(f"Cannot read JSON artifact: {path}") from exc


def _run_git(directory, *args):
    try:
        result = subprocess.run(
            ["git", "--no-optional-locks", *args],
            cwd=directory,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=120,
            check=False,
            **background_process_kwargs(),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ReplayError(f"Git diagnostic could not complete: {exc}") from exc
    return {"code": result.returncode, "output": result.stdout[-2000:],
            "error": result.stderr[-2000:]}


def _run_dir(run_dir):
    path = Path(run_dir).expanduser().resolve()
    state = path / "state.json"
    if not state.is_file():
        raise ReplayError(f"Vanguard run not found: {path}")
    return path, _read_json(state)


def _manifest(path):
    document = _read_json(path)
    if not isinstance(document, dict) or document.get("schema_version") != 1:
        raise ReplayError(f"Unsupported evaluation manifest: {path}")
    if not isinstance(document.get("events"), list):
        raise ReplayError(f"Evaluation manifest has no events: {path}")
    return document


def _manifest_files(run_dir):
    root = Path(run_dir) / "evaluation"
    if not root.is_dir():
        return []
    return sorted(root.glob("run.json")) + sorted(root.glob("*/*"))


def _event_counts(document):
    counts = {}
    for event in document["events"]:
        key = f"{event.get('phase', 'unknown')}:{event.get('status', 'unknown')}"
        counts[key] = counts.get(key, 0) + 1
    return counts


def summary(run_dir, task_id=None, attempt=None):
    """Return metadata-only evidence; never include prompts, transcripts or payloads."""
    path, state = _run_dir(run_dir)
    manifests = []
    for candidate in _manifest_files(path):
        if not candidate.is_file() or is_link(candidate.lstat()):
            raise ReplayError(f"Evaluation artifact is not a regular file: {candidate}")
        if candidate.name != "run.json":
            if len(candidate.parts) < 2:
                continue
            candidate_task = candidate.parent.name
            try:
                candidate_attempt = int(candidate.stem)
            except ValueError:
                continue
            if task_id is not None and candidate_task != task_id:
                continue
            if attempt is not None and candidate_attempt != attempt:
                continue
        elif task_id is not None or attempt is not None:
            continue
        document = _manifest(candidate)
        manifests.append({
            "path": str(candidate.relative_to(path)).replace("\\", "/"),
            "task_id": document.get("task_id"),
            "attempt": document.get("attempt"),
            "provenance": document.get("provenance", "unknown"),
            "events": len(document["events"]),
            "event_counts": _event_counts(document),
        })
    return {"schema_version": 1, "run_id": state.get("run_id"), "status": state.get("status"),
            "repo": state.get("repo"), "integration_path": state.get("integration_path"),
            "manifests": manifests, "raw_payloads": False,
            "note": "Diagnostic metadata is not an acceptance verdict."}


def _integration_directory(run_dir, state):
    candidate = Path(state.get("integration_path", "")).expanduser().resolve()
    run_root = Path(run_dir).resolve()
    if not candidate.is_dir() or not candidate.is_relative_to(run_root):
        raise ReplayError("Integration worktree is missing or outside the run")
    return candidate


def replay(run_dir, check):
    """Run one built-in, non-mutating Git diagnostic against the current snapshot."""
    if check not in SAFE_CHECKS:
        raise ReplayError(f"Unknown safe diagnostic: {check}")
    path, state = _run_dir(run_dir)
    directory = _integration_directory(path, state)
    result = _run_git(directory, "diff", "--check") if check == "git-diff-check" \
        else _run_git(directory, "status", "--porcelain")
    return {"schema_version": 1, "run_id": state.get("run_id"), "check": check,
            "worktree": str(directory), "mutated": False, "acceptance": "not-authorized",
            "provenance": "unverified", "result": result}
