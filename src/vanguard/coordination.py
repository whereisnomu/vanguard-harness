"""Project-scoped leases that coordinate independent Vanguard runs."""

import hashlib
import json
import os
import socket
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .contracts import overlap, safe_relative
from .process import git, process_alive, process_identity
from .storage import save_json


COORDINATION_VERSION = 1


class CoordinationError(RuntimeError):
    """Raised when the project coordination registry cannot be trusted."""


class CoordinationConflict(CoordinationError):
    """Raised when another live run owns an overlapping path set."""

    def __init__(self, conflicts, waited_seconds=0, *, reason=None):
        self.conflicts = conflicts
        self.waited_seconds = waited_seconds
        self.reason = reason
        owners = ", ".join(f"{row['run_id']} ({', '.join(row['paths'])})" for row in conflicts)
        super().__init__(reason or f"Project paths are reserved by another run: {owners}")


class FileLock:
    """A short OS lock whose ownership is released by the operating system on crash."""

    def __init__(self, path, *, blocking=False, retry=None):
        self.path = Path(path)
        self.blocking = blocking
        self.retry = retry

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # O_APPEND would add a byte on every acquisition; open read-write and
        # only seed the lock region once.
        descriptor = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        self.file = os.fdopen(descriptor, "r+b")
        if self.file.seek(0, os.SEEK_END) == 0:
            self.file.write(b"0")
            self.file.flush()
        self.file.seek(0)
        try:
            while True:
                try:
                    self._acquire()
                    break
                except OSError:
                    if self.retry is None:
                        raise RuntimeError(f"Lock is already held: {self.path}") from None
                    self.retry()
        except BaseException:
            self.file.close()
            raise
        return self

    def _acquire(self):
        if os.name == "nt":
            import msvcrt
            mode = msvcrt.LK_LOCK if self.blocking else msvcrt.LK_NBLCK
            msvcrt.locking(self.file.fileno(), mode, 1)
        else:
            import fcntl
            mode = fcntl.LOCK_EX if self.blocking else fcntl.LOCK_EX | fcntl.LOCK_NB
            fcntl.flock(self.file, mode)

    def __exit__(self, *args):
        self.file.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(self.file.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(self.file, fcntl.LOCK_UN)
        self.file.close()


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


def _common_git_dir(path):
    # Git searches parent directories. A temporary non-repository directory
    # inside a checkout must never acquire the parent project's registry.
    try:
        top = git(path, "rev-parse", "--show-toplevel")
        if not top or Path(top).resolve() != path:
            return None
        common = git(path, "rev-parse", "--git-common-dir")
    except (OSError, RuntimeError):
        return None
    if not common:
        return None
    common_path = Path(common)
    return (common_path if common_path.is_absolute() else path / common_path).resolve()


def repo_identity(repo):
    """Canonical project identity shared by every linked Git worktree.

    Linked worktrees have different top-level paths but one common Git
    directory. Keying leases by that directory lets a claim from one worktree
    reserve paths for another. Separate clones keep different directories and
    stay isolated. A directory that is not a Git repository falls back to its
    resolved path.
    """
    path = Path(repo).expanduser().resolve()
    return str(_common_git_dir(path) or path)


def project_metadata_dir(repo):
    """Return storage shared by all clients and linked worktrees of this Git project."""
    path = Path(repo).expanduser().resolve()
    common = _common_git_dir(path)
    return common / "vanguard" if common else None

def _repo_key(identity):
    return hashlib.sha256(str(identity).casefold().encode("utf-8")).hexdigest()[:16]


def _validate_paths(paths):
    if not isinstance(paths, (list, tuple, set)) or not paths:
        raise CoordinationError("A coordination claim needs at least one literal path")
    values = []
    for path in paths:
        try:
            values.append(safe_relative(path))
        except ValueError as error:
            raise CoordinationError(f"Invalid coordination path: {path!r}") from error
    if len(values) != len(set(values)):
        raise CoordinationError("A coordination claim must not repeat paths")
    return sorted(values)


def _read_registry(path, repo):
    if not path.exists():
        return {"version": COORDINATION_VERSION, "repo": str(repo), "claims": []}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CoordinationError(f"Cannot read coordination registry: {path}") from error
    if not isinstance(value, dict) or value.get("version") != COORDINATION_VERSION \
            or value.get("repo") != str(repo) or not isinstance(value.get("claims"), list):
        raise CoordinationError("Coordination registry has an unsupported shape or project identity")
    if len(value["claims"]) > 128:
        raise CoordinationError("Coordination registry contains too many claims")
    for claim in value["claims"]:
        if not isinstance(claim, dict) or not isinstance(claim.get("run_id"), str) \
                or not isinstance(claim.get("run_dir"), str) or not isinstance(claim.get("owner"), str) \
                or type(claim.get("pid")) is not int or not isinstance(claim.get("paths"), list) \
                or not isinstance(claim.get("heartbeat_at"), str) \
                or not isinstance(claim.get("lease_until"), (int, float)):
            raise CoordinationError("Coordination registry contains a malformed claim")
        claim["paths"] = _validate_paths(claim["paths"])
    return value


class ProjectLease:
    def __init__(self, coordinator, run_id, owner, lease_seconds, record):
        self.coordinator = coordinator
        self.run_id = run_id
        self.owner = owner
        self.lease_seconds = lease_seconds
        self.record = record
        self.stop_event = threading.Event()
        self.thread = None
        self.error = None

    def start_heartbeat(self):
        if self.thread is not None:
            return
        self.thread = threading.Thread(target=self._heartbeat_loop, name=f"vanguard-lease-{self.run_id}",
                                       daemon=True)
        self.thread.start()

    def _heartbeat_loop(self):
        interval = max(1.0, min(30.0, self.lease_seconds / 3))
        while not self.stop_event.wait(interval):
            try:
                self.heartbeat()
            except BaseException as error:
                self.error = f"{type(error).__name__}: {error}"
                return

    def heartbeat(self):
        updated = self.coordinator.heartbeat(self.run_id, self.owner, self.lease_seconds)
        if not updated:
            raise CoordinationError(f"Lease is no longer owned by this process: {self.run_id}")
        self.record = updated
        return updated

    def release(self):
        self.stop_event.set()
        if self.thread is not None and self.thread is not threading.current_thread():
            self.thread.join(timeout=2)
        return self.coordinator.release(self.run_id, self.owner)


class ProjectCoordinator:
    """Coordinate run-level literal path claims for one Git project."""

    def __init__(self, storage_root, repo, *, lease_seconds=300, poll_seconds=2):
        self.storage_root = Path(storage_root).resolve()
        self.repo = Path(repo).resolve()
        self.identity = repo_identity(self.repo)
        metadata = project_metadata_dir(self.repo)
        self.directory = (metadata / "coordination" if metadata is not None
                          else self.storage_root / "coordination" / _repo_key(self.identity))
        self.registry_path = self.directory / "claims.json"
        self.lock_path = self.directory / "claims.lock"
        self.lease_seconds = lease_seconds
        self.poll_seconds = poll_seconds
        self.owner = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex}"

    def active_claims(self, refresh=True):
        """Return live claims. ``refresh=False`` never writes (read-only tools)."""
        if not refresh:
            return [dict(claim) for claim in _read_registry(self.registry_path, self.identity)["claims"]
                    if claim["lease_until"] > time.time()]
        with FileLock(self.lock_path, blocking=True):
            state = _read_registry(self.registry_path, self.identity)
            state, changed = self._prune(state)
            if changed:
                save_json(self.registry_path, state)
            return [dict(claim) for claim in state["claims"]]

    def acquire(self, run_id, run_dir, paths, *, wait_seconds=0, on_wait=None,
                deadline=None, cancel_event=None):
        if not isinstance(run_id, str) or not run_id.strip():
            raise CoordinationError("run_id is required for coordination")
        if type(self.lease_seconds) is not int or self.lease_seconds < 5:
            raise CoordinationError("lease_seconds must be an integer >= 5")
        if wait_seconds is not None and (type(wait_seconds) is not int or wait_seconds < 0):
            raise CoordinationError("wait_seconds must be a non-negative integer or null")
        paths = _validate_paths(paths)
        started = time.monotonic()
        owner = self.owner
        deadline = None if deadline is None else float(deadline)

        def check_wait():
            now = time.monotonic()
            if cancel_event is not None and cancel_event.is_set():
                raise CoordinationConflict([], now - started, reason="Project lease wait cancelled")
            if deadline is not None and now >= deadline:
                raise CoordinationConflict([], now - started, reason="Run deadline expired waiting for project lease")

        def pause(seconds):
            if cancel_event is None:
                time.sleep(seconds)
            else:
                cancel_event.wait(seconds)

        def retry_lock():
            check_wait()
            waited = time.monotonic() - started
            if wait_seconds is not None and waited >= wait_seconds:
                raise CoordinationConflict([], waited, reason="Project coordination lock is busy")
            delay = 0.05 if deadline is None else min(0.05, max(0, deadline - time.monotonic()))
            pause(delay)

        bounded = deadline is not None or cancel_event is not None
        while True:
            check_wait()
            conflicts = []
            with FileLock(self.lock_path, blocking=not bounded, retry=retry_lock if bounded else None):
                state = _read_registry(self.registry_path, self.identity)
                state, changed = self._prune(state)
                check_wait()
                current = next((claim for claim in state["claims"] if claim["run_id"] == run_id), None)
                if current is not None and current["owner"] == owner:
                    current["heartbeat_at"] = _utc_now()
                    current["lease_until"] = time.time() + self.lease_seconds
                    save_json(self.registry_path, state)
                    return ProjectLease(self, run_id, owner, self.lease_seconds, dict(current))
                conflicts = [claim for claim in state["claims"]
                             if ((claim["run_id"] != run_id and overlap(paths, claim["paths"]))
                                 or (claim["run_id"] == run_id and claim["owner"] != owner))]
                if not conflicts:
                    now = _utc_now()
                    claim = {"version": COORDINATION_VERSION, "run_id": run_id,
                             "run_dir": str(Path(run_dir).resolve()), "repo": self.identity,
                             "paths": paths, "owner": owner, "pid": os.getpid(),
                             "creation_time": process_identity(os.getpid()),
                             "created_at": now, "heartbeat_at": now,
                             "lease_until": time.time() + self.lease_seconds, "status": "active"}
                    state["claims"].append(claim)
                    save_json(self.registry_path, state)
                    return ProjectLease(self, run_id, owner, self.lease_seconds, claim)
                if changed:
                    save_json(self.registry_path, state)
            waited = time.monotonic() - started
            if on_wait:
                on_wait([dict(claim) for claim in conflicts], waited)
            if wait_seconds is not None and waited >= wait_seconds:
                raise CoordinationConflict(conflicts, waited)
            delays = [self.poll_seconds]
            if wait_seconds is not None:
                delays.append(max(0.0, wait_seconds - waited))
            if deadline is not None:
                delays.append(max(0.0, deadline - time.monotonic()))
            pause(max(0.001, min(delays)))

    def heartbeat(self, run_id, owner, lease_seconds=None):
        with FileLock(self.lock_path, blocking=True):
            state = _read_registry(self.registry_path, self.identity)
            state, changed = self._prune(state)
            claim = next((row for row in state["claims"]
                          if row["run_id"] == run_id and row["owner"] == owner), None)
            if claim is None:
                if changed:
                    save_json(self.registry_path, state)
                return None
            now = _utc_now()
            claim["heartbeat_at"] = now
            claim["lease_until"] = time.time() + (lease_seconds or self.lease_seconds)
            save_json(self.registry_path, state)
            return dict(claim)

    def release(self, run_id, owner):
        with FileLock(self.lock_path, blocking=True):
            state = _read_registry(self.registry_path, self.identity)
            state, changed = self._prune(state)
            before = len(state["claims"])
            state["claims"] = [claim for claim in state["claims"]
                                if not (claim["run_id"] == run_id and claim["owner"] == owner)]
            removed = len(state["claims"]) != before
            if removed or changed:
                save_json(self.registry_path, state)
            return removed

    def _prune(self, state):
        now = time.time()
        host = socket.gethostname()
        active = [claim for claim in state["claims"] if not self._stale(claim, now, host)]
        return ({**state, "claims": active}, len(active) != len(state["claims"]))

    @staticmethod
    def _stale(claim, now, host):
        """An expired lease is stale, and so is a local owner whose process died."""
        if claim["lease_until"] <= now:
            return True
        owner_host = str(claim.get("owner", "")).split(":")[0]
        if owner_host and owner_host == host:
            return not process_alive(claim.get("pid"), claim.get("creation_time"))
        return False
