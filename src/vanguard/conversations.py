"""Read the durable job artifacts as a compact, project-scoped chat history."""

import json
from pathlib import Path


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _short_title(plan, request, fallback):
    value = str((plan or {}).get("name") or "").strip()
    if not value:
        value = next((line.strip() for line in request.splitlines() if line.strip()), fallback)
    return value if len(value) <= 72 else value[:69].rstrip() + "…"


def list_conversations(jobs_dir, repo):
    """Return newest-first, valid job records scoped to one Git repository."""
    jobs_dir = Path(jobs_dir)
    if not jobs_dir.is_dir():
        return []
    repo = Path(repo).resolve()
    records = []
    for manifest_path in jobs_dir.glob("*/lifecycle.json"):
        lifecycle = _read_json(manifest_path)
        if not lifecycle or not lifecycle.get("repo"):
            continue
        try:
            if Path(lifecycle["repo"]).resolve() != repo:
                continue
        except (OSError, RuntimeError):
            continue
        job_dir = manifest_path.parent
        plan = _read_json(job_dir / "plan.json")
        if not isinstance(plan, dict):
            continue
        try:
            request = (job_dir / "request.md").read_text(encoding="utf-8")
        except OSError:
            request = ""
        records.append({
            "id": lifecycle.get("job_id", job_dir.name),
            "job_dir": job_dir,
            "title": _short_title(plan, request, job_dir.name),
            "phase": lifecycle.get("phase", "unknown"),
            "created_at": lifecycle.get("created_at", ""),
            "updated_at": lifecycle.get("updated_at", ""),
            "backend": lifecycle.get("backend", ""),
            "model": lifecycle.get("model"),
        })
    return sorted(records, key=lambda item: (item["updated_at"], item["created_at"], item["id"]), reverse=True)


def read_conversation(job_dir, progress_limit=300):
    """Load a chat view from request, plan, lifecycle and worker checkpoint files."""
    job_dir = Path(job_dir).resolve()
    lifecycle = _read_json(job_dir / "lifecycle.json")
    plan = _read_json(job_dir / "plan.json")
    if not lifecycle or not isinstance(plan, dict):
        raise ValueError(f"Conversation artifacts are incomplete: {job_dir}")
    try:
        request = (job_dir / "request.md").read_text(encoding="utf-8")
    except OSError:
        request = ""
    log_path = job_dir / "progress.log"
    try:
        with log_path.open("r", encoding="utf-8", errors="replace") as stream:
            progress = list(stream)[-progress_limit:]
    except OSError:
        progress = []
    run_state = _read_json(job_dir.parent.parent / "runs" / job_dir.name / "state.json") or {}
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
