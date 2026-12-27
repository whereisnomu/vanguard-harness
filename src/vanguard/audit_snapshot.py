"""Read-only, bounded fingerprints of a Git worktree for audit preparation."""

import hashlib
import json
import os
import stat
import subprocess
from pathlib import Path

from .agents import private

MAX_FILES = 10000
MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_TOTAL_BYTES = 256 * 1024 * 1024


def _git_bytes(repo, *args):
    return subprocess.run(
        ["git", "--no-optional-locks", *args], cwd=repo, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120, check=True,
    ).stdout


def _linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def _snapshot(repo):
    repo = Path(repo).resolve()
    head = _git_bytes(repo, "rev-parse", "HEAD").decode("ascii").strip()
    index = _git_bytes(repo, "ls-files", "--stage", "-z")
    names = _git_bytes(repo, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
    paths = []
    for raw in sorted(set(names.split(b"\0")) - {b""}):
        name = os.fsdecode(raw)
        relative = Path(name)
        if relative.is_absolute() or relative.drive or ".." in relative.parts:
            raise ValueError("Invalid path in audit snapshot")
        if private(name):
            continue
        path = repo
        for part in relative.parts[:-1]:
            path = path / part
            try:
                if _linked(path.lstat()):
                    raise ValueError("Audit snapshot crosses a link or reparse point")
            except FileNotFoundError:
                break
        path = repo / relative
        try:
            info = path.lstat()
        except (FileNotFoundError, NotADirectoryError):
            paths.append((name, "missing"))
            continue
        if _linked(info):
            raise ValueError("Audit snapshot contains a link or reparse point")
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Audit snapshot contains an unsupported file type")
        if info.st_size > MAX_FILE_BYTES:
            raise ValueError("Audit file exceeds the bounded fingerprint limit")
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        paths.append((name, info.st_size, digest))
        if len(paths) > MAX_FILES or sum(row[1] for row in paths if len(row) == 3) > MAX_TOTAL_BYTES:
            raise ValueError("Audit snapshot exceeds bounded fingerprint limits")
    fingerprint = hashlib.sha256(json.dumps(paths, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    index_digest = hashlib.sha256(index).hexdigest()
    snapshot_id = hashlib.sha256(f"{head}:{index_digest}:{fingerprint}".encode()).hexdigest()
    return {"head": head, "index_sha256": index_digest, "fingerprint": fingerprint,
            "snapshot_id": snapshot_id, "execution_allowed": False}


def create_snapshot(repo):
    """Capture HEAD and a bounded fingerprint without changing Git or source files."""
    return _snapshot(repo)


def is_stale(repo, snapshot):
    """Return whether the worktree no longer matches an audit snapshot."""
    current = _snapshot(repo)
    return any(current[key] != snapshot.get(key) for key in ("head", "index_sha256", "fingerprint"))
