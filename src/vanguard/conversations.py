"""Read the durable job artifacts as a compact, project-scoped chat history."""

import json
import stat
from pathlib import Path

MAX_LIFECYCLE_BYTES = 64 * 1024
MAX_PLAN_BYTES = 1024 * 1024
MAX_REQUEST_BYTES = 4 * 1024 * 1024
MAX_PROGRESS_BYTES = 1024 * 1024
MAX_RUN_STATE_BYTES = 1024 * 1024


def _read_bytes(path, maximum):
    path = Path(path)
    if _is_reparse(path):
        raise ValueError("Conversation artifact is a reparse point")
    size = path.stat().st_size
    if size < 0 or size > maximum:
        raise ValueError("Conversation artifact exceeds its byte limit")
    return path.read_bytes()


def _read_json(path, maximum):
    try:
        return json.loads(_read_bytes(path, maximum).decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _read_text(path, maximum):
    return _read_bytes(path, maximum).decode("utf-8", errors="replace")


def _is_reparse(path):
    try:
        value = Path(path).lstat()
    except OSError:
        return False
    attrs = getattr(value, "st_file_attributes", 0)
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return stat.S_ISLNK(value.st_mode) or bool(attrs & reparse_flag)


def _short_title(plan, request, fallback):
    value = str((plan or {}).get("name") or "").strip()
    if not value:
        value = next((line.strip() for line in request.splitlines() if line.strip()), fallback)
    return value if len(value) <= 72 else value[:69].rstrip() + "…"


def list_conversations(jobs_dir, repo=None, *, metadata_only=False):
    """Return newest-first, bounded job records; metadata_only never reads request text."""
    jobs_dir = Path(jobs_dir)
    if not jobs_dir.is_dir() or _is_reparse(jobs_dir) or _is_reparse(jobs_dir.parent):
        return []
    repo = Path(repo).resolve() if repo is not None else None
    records = []
    for job_dir in jobs_dir.iterdir():
        if not job_dir.is_dir() or _is_reparse(job_dir):
            continue
        manifest_path = job_dir / "lifecycle.json"
        lifecycle = _read_json(manifest_path, MAX_LIFECYCLE_BYTES)
        if not lifecycle or not lifecycle.get("repo"):
            continue
        try:
            project = Path(lifecycle["repo"]).resolve()
            if repo is not None and project != repo:
                continue
        except (OSError, RuntimeError):
            continue
        plan = _read_json(job_dir / "plan.json", MAX_PLAN_BYTES)
        if not isinstance(plan, dict):
            continue
        if metadata_only:
            request = ""
        else:
            try:
                request = _read_text(job_dir / "request.md", MAX_REQUEST_BYTES)
            except (OSError, ValueError):
                request = ""
        records.append({
            "id": lifecycle.get("job_id", job_dir.name),
            "job_dir": job_dir,
            "project": str(project),
            "title": _short_title(plan, request, job_dir.name),
            "phase": lifecycle.get("phase", "unknown"),
            "created_at": lifecycle.get("created_at", ""),
            "updated_at": lifecycle.get("updated_at", ""),
            "backend": lifecycle.get("backend", ""),
            "model": lifecycle.get("model"),
        })
    return sorted(records, key=lambda item: (item["updated_at"], item["created_at"], item["id"]), reverse=True)


def read_conversation(job_dir, progress_limit=300, *, include_progress=True):
    """Load a bounded chat view from durable job artifacts and optional progress."""
    source_dir = Path(job_dir)
    if _is_reparse(source_dir) or _is_reparse(source_dir.parent) or _is_reparse(source_dir.parent.parent):
        raise ValueError("Conversation directory is a reparse point")
    job_dir = source_dir.resolve()
    lifecycle = _read_json(job_dir / "lifecycle.json", MAX_LIFECYCLE_BYTES)
    plan = _read_json(job_dir / "plan.json", MAX_PLAN_BYTES)
    if not lifecycle or not isinstance(plan, dict):
        raise ValueError(f"Conversation artifacts are incomplete: {job_dir}")
    try:
        request = _read_text(job_dir / "request.md", MAX_REQUEST_BYTES)
    except (OSError, ValueError):
        if (job_dir / "request.md").is_file() and not _is_reparse(job_dir / "request.md"):
            raise ValueError(f"Conversation request exceeds its byte limit: {job_dir}") from None
        request = ""
    progress = []
    if include_progress:
        log_path = job_dir / "progress.log"
        try:
            progress = _read_text(log_path, MAX_PROGRESS_BYTES).splitlines(keepends=True)[-progress_limit:]
        except (OSError, ValueError):
            progress = []
    vanguard_dir = job_dir.parent.parent
    runs_dir = vanguard_dir / "runs"
    run_dir = runs_dir / job_dir.name
    if any(_is_reparse(path) for path in (vanguard_dir, runs_dir, run_dir)):
        run_state = {}
    else:
        run_state = _read_json(run_dir / "state.json", MAX_RUN_STATE_BYTES) or {}
    return {
        "job_dir": job_dir,
        "request": request,
        "plan": plan,
        "lifecycle": lifecycle,
        "progress": "".join(progress),
        "run_state": run_state,
        "title": _short_title(plan, request, job_dir.name),
    }


def append_progress(job_dir, line):
    """Persist one visible worker event without copying the full chat into model context."""
    if not job_dir:
        return
    path = Path(job_dir) / "progress.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(str(line).rstrip("\r\n") + "\n")
