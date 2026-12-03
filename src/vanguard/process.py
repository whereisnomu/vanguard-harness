"""Bounded, shell-free subprocess execution; terminate descendants on timeout."""

import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def background_process_kwargs():
    """Hide the console for non-interactive subprocesses on Windows."""
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


def python_executable():
    """Use the console-capable interpreter when the desktop UI itself runs under pythonw."""
    return os.environ.get("VANGUARD_PYTHON", sys.executable)


def run(argv, cwd, timeout=120, env=None, input_text=None, inherit_env=True):
    argv = [python_executable() if a == "{python}" else a for a in argv]
    if inherit_env:
        variables = dict(os.environ)
    else:
        allowed = {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "TMPDIR",
                   "USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA", "SYSTEMDRIVE", "HOMEDRIVE", "HOMEPATH"}
        variables = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    variables.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    variables.update(env or {})
    started = time.monotonic()
    # A file prevents deadlock and unbounded RAM from noisy check commands.
    with tempfile.TemporaryFile() as log:
        p = subprocess.Popen(argv, cwd=cwd, env=variables,
                             stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
                             stdout=log, stderr=subprocess.STDOUT,
                             start_new_session=os.name != "nt", **background_process_kwargs())
        timed_out = False
        try:
            if input_text is None:
                p.wait(timeout=timeout)
            else:
                p.communicate(input=input_text.encode("utf-8"), timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"],
                               capture_output=True, check=False, **background_process_kwargs())
            else:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            p.wait()
        log.seek(0, 2)
        length = log.tell()
        log.seek(max(0, length - 32000))
        output = log.read().decode("utf-8", errors="replace")
    return {"argv": argv, "code": 124 if timed_out else p.returncode, "output": output,
            "timeout": timed_out, "seconds": round(time.monotonic() - started, 3)}


def git(repo, *args):
    try:
        result = subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=Path(repo),
                                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                encoding="utf-8", errors="replace",
                                timeout=120, check=False, **background_process_kwargs())
    except subprocess.TimeoutExpired as error:
        output = "\n".join(part for part in (error.stdout, error.stderr) if part)
        raise RuntimeError(f"git {' '.join(args[:3])} timed out: {output}") from None
    if result.returncode:
        detail = result.stderr or result.stdout
        raise RuntimeError(f"git {' '.join(args[:3])}: {detail}")
    return result.stdout.strip()


def git_snapshot(repo):
    """Return stable, machine-readable identity and status for a Git worktree."""
    worktree = Path(repo).resolve()
    root = Path(git(repo, "rev-parse", "--show-toplevel")).resolve()
    git_dir = Path(git(repo, "rev-parse", "--git-dir"))
    common_dir = Path(git(repo, "rev-parse", "--git-common-dir"))
    if not git_dir.is_absolute():
        git_dir = worktree / git_dir
    if not common_dir.is_absolute():
        common_dir = worktree / common_dir
    return {
        "worktree": worktree.as_posix(),
        "root": root.as_posix(),
        "git_dir": git_dir.resolve().as_posix(),
        "common_dir": common_dir.resolve().as_posix(),
        "branch": git(repo, "branch", "--show-current") or None,
        "head": git(repo, "rev-parse", "HEAD"),
        "status": git(repo, "status", "--porcelain=v2", "-z", "--branch"),
        "worktrees": git(repo, "worktree", "list", "--porcelain", "-z"),
    }
