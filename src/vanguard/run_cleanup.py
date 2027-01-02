"""Conservative cleanup of generated files and completed Vanguard worktrees."""

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from .coordination import FileLock
from .evaluation import git_bytes, is_link
from .process import git
from .storage import read_json, save_json


def _plain_directory(path):
    try:
        return path.is_dir() and not is_link(path.lstat())
    except OSError:
        return False


def _within_plain_directory(path, root):
    try:
        parts = path.relative_to(root).parts
    except ValueError:
        return False
    if not parts or ".." in parts or not _plain_directory(root):
        return False
    current = root
    for part in parts:
        current /= part
        if not _plain_directory(current):
            return False
    return True


def _worktrees(repo):
    rows = {}
    for block in git_bytes(repo, "worktree", "list", "--porcelain", "-z").split(b"\0\0"):
        fields = {}
        for field in block.split(b"\0"):
            key, _, value = field.partition(b" ")
            fields[key.decode("ascii")] = value.decode("utf-8", "surrogateescape")
        if "worktree" in fields:
            rows[Path(fields["worktree"])] = fields
    return rows


def _owned_worktrees(repo, root, state):
    run_id = state.get("run_id", "")
    if (state.get("status") not in {"complete", "failed"} or not re.fullmatch(r"[a-zA-Z0-9_-]+", run_id)
            or Path(state.get("repo", "")).resolve() != repo):
        return []
    prefix = f"vanguard/{run_id}/"
    expected = [(root / "integration", state.get("integration_branch"))]
    for task in state.get("tasks", {}).values():
        if task.get("path") and task.get("branch"):
            path = Path(task["path"])
            if path.parent == root / "workers" and path.name == task["branch"].removeprefix(prefix):
                expected.append((path, task["branch"]))
    if state.get("integration_branch") != prefix + "integration":
        return []
    registered = _worktrees(repo)
    return [(path, branch, registered[path].get("HEAD")) for path, branch in expected
            if branch and branch.startswith(prefix) and path in registered
            and "locked" not in registered[path] and "prunable" not in registered[path]
            and registered[path].get("branch") == "refs/heads/" + branch
            and _within_plain_directory(path, root)]


def _cargo_target(worktree):
    target = worktree / "target"
    if not _plain_directory(target) or not (worktree / "Cargo.toml").is_file():
        return None
    if not ((target / ".rustc_info.json").is_file() or (target / "CACHEDIR.TAG").is_file()):
        return None
    allowed = {".rustc_info.json", "CACHEDIR.TAG", ".future-incompat-report.json",
               "debug", "release", "doc", "tmp", "package"}
    for entry in target.iterdir():
        if entry.name not in allowed:
            if not (entry.is_dir() and any((entry / profile).is_dir() for profile in ("debug", "release"))):
                return None
    for directory, dirs, files in os.walk(target, followlinks=False, onerror=_raise):
        for name in dirs + files:
            if is_link((Path(directory) / name).lstat()):
                return None
    return target


def _raise(error):
    raise error


def _report(root):
    manifest = root / "cleanup.json"
    try:
        if is_link(manifest.lstat()):
            raise ValueError("Linked cleanup report")
    except FileNotFoundError:
        pass
    report = read_json(manifest, {})
    if not isinstance(report, dict):
        raise ValueError("Invalid cleanup report")
    for key in ("removed_targets", "removed_worktrees", "worktree_records", "errors", "interrupted"):
        if not isinstance(report.setdefault(key, []), list):
            raise ValueError("Invalid cleanup report")
    if pending := report.pop("pending", None):
        report["interrupted"].append(pending)
    return report


def _merge_report(report, other):
    for key in ("removed_targets", "removed_worktrees", "worktree_records", "errors", "interrupted"):
        for item in other[key]:
            if item not in report[key]:
                report[key].append(item)


def _clean_run(repo, root, state, report, *, remove_worktrees):
    manifest_path = root / "cleanup.json"
    for path, branch, head in _owned_worktrees(repo, root, state):
        try:
            if git_bytes(path, "status", "--porcelain=v1", "-z", "--untracked-files=all"):
                continue
            target = _cargo_target(path)
            if target and not git_bytes(path, "ls-files", "-z", "--", "target"):
                try:
                    git(path, "check-ignore", "-q", "--", "target/")
                except RuntimeError:
                    target = None
                if target:
                    report["pending"] = {"target": str(target)}
                    save_json(manifest_path, report)
                    shutil.rmtree(target)
                    report["removed_targets"].append(str(target))
                    report.pop("pending", None)
                    save_json(manifest_path, report)
            if remove_worktrees:
                # Git can remove ignored files, so explicitly require an entirely clean tree.
                if git_bytes(path, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignored=matching"):
                    continue
                if git(path, "rev-parse", "HEAD") != head or git(repo, "rev-parse", branch) != head:
                    continue
                report["pending"] = {"worktree": str(path), "branch": branch, "head": head}
                save_json(manifest_path, report)
                git(repo, "worktree", "remove", str(path))
                report["removed_worktrees"].append(str(path))
                report["worktree_records"].append(report["pending"])
                report.pop("pending", None)
                save_json(manifest_path, report)
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            report["errors"].append(f"{path}: {error}")
    save_json(manifest_path, report)


def cleanup_completed_run(repo, run_dir, state, *, keep=3, min_age_days=7, now=None):
    """Clean this completed run's Cargo outputs and eligible older worktrees.

    The caller holds this run's lock. Branches, state and evidence are retained.
    Other runs are locked independently before any mutation.
    """
    repo, root = Path(repo).resolve(), Path(run_dir).absolute()
    if state.get("status") not in {"complete", "failed"}:
        return {"removed_targets": [], "removed_worktrees": [], "errors": []}
    if not _within_plain_directory(root, root.parent):
        return {"removed_targets": [], "removed_worktrees": [], "errors": []}
    report = _report(root)
    _clean_run(repo, root, state, report, remove_worktrees=False)
    if state.get("status") != "complete":
        return report
    runs = root.parent
    if runs.name != "runs" or runs.parent.name != ".vanguard" or keep < 1:
        return report
    completed = []
    for candidate in runs.iterdir():
        if not _plain_directory(candidate):
            continue
        try:
            snapshot = candidate / "state.json"
            if is_link(snapshot.lstat()):
                continue
            saved = json.loads(snapshot.read_text(encoding="utf-8"))
            if saved.get("status") == "complete" and Path(saved.get("repo", "")).resolve() == repo:
                completed.append((snapshot.stat().st_mtime, candidate))
        except (OSError, ValueError, TypeError):
            continue
    completed.sort(key=lambda item: (item[0], str(item[1])), reverse=True)
    cutoff = (time.time() if now is None else now) - min_age_days * 86400
    for modified, candidate in completed[keep:]:
        if candidate == root or modified > cutoff:
            continue
        try:
            try:
                if is_link((candidate / "run.lock").lstat()):
                    continue
            except FileNotFoundError:
                pass
            with FileLock(candidate / "run.lock"):
                snapshot = candidate / "state.json"
                if is_link(snapshot.lstat()) or snapshot.stat().st_mtime != modified:
                    continue
                saved = json.loads(snapshot.read_text(encoding="utf-8"))
                old_report = _report(candidate)
                _clean_run(repo, candidate, saved, old_report, remove_worktrees=True)
                _merge_report(report, old_report)
        except (OSError, ValueError, TypeError, RuntimeError, subprocess.SubprocessError) as error:
            report["errors"].append(f"{candidate}: {error}")
    save_json(root / "cleanup.json", report)
    return report
