"""Bounded, shell-free subprocess execution; terminate descendants on timeout."""

import os
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import nullcontext
from pathlib import Path

from .redact import credential_arguments, redact, redact_argv, secrets_from_environ


def background_process_kwargs():
    """Hide the console for non-interactive subprocesses on Windows."""
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


def python_executable():
    """Use the console-capable interpreter when the desktop UI itself runs under pythonw."""
    return os.environ.get("VANGUARD_PYTHON", sys.executable)


CHECK_ENV_ALLOWLIST = frozenset({
    "PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "TMPDIR",
    "USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA", "SYSTEMDRIVE", "HOMEDRIVE", "HOMEPATH",
})


def local_environment():
    """Keep local adapter processes away from credential-bearing environment variables."""
    names = CHECK_ENV_ALLOWLIST | {"LANG", "LC_ALL", "DISPLAY", "WAYLAND_DISPLAY"}
    return {name: value for name, value in os.environ.items() if name.upper() in names}


def _kernel32():
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.GetProcessTimes.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.FILETIME),
                                        ctypes.POINTER(wintypes.FILETIME),
                                        ctypes.POINTER(wintypes.FILETIME),
                                        ctypes.POINTER(wintypes.FILETIME))
    kernel32.GetProcessTimes.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    return ctypes, wintypes, kernel32


def _creation_time(ctypes, wintypes, kernel32, handle):
    created, exited, kernel, user = (wintypes.FILETIME() for _ in range(4))
    if not kernel32.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited),
                                    ctypes.byref(kernel), ctypes.byref(user)):
        return None
    return (created.dwHighDateTime << 32) | created.dwLowDateTime


def _linux_start_time(stat_text):
    """Parse field 22 (starttime) from /proc/<pid>/stat text."""
    # The comm field may contain spaces and parentheses, so split after the last ')'.
    close = stat_text.rfind(")")
    if close < 0:
        return None
    fields = stat_text[close + 1:].split()
    try:
        # fields[0] is field 3 (state); field 22 is index 19.
        return int(fields[19])
    except (IndexError, ValueError):
        return None


def _linux_creation_time(pid):
    try:
        return _linux_start_time(Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return None


def _ps_creation_time(pid):
    """Creation time from ``ps -o lstart=`` for macOS and other POSIX systems."""
    try:
        result = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True,
                                text=True, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode or not result.stdout.strip():
        return None
    try:
        return int(time.mktime(time.strptime(result.stdout.strip(), "%a %b %d %H:%M:%S %Y")))
    except (OverflowError, ValueError):
        return None


def process_identity(pid):
    """Creation timestamp that distinguishes a reused PID from the original process."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return None
    if pid <= 0 or pid > 2**31 - 1:
        return None
    if os.name == "nt":
        ctypes, wintypes, kernel32 = _kernel32()
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return None
        try:
            return _creation_time(ctypes, wintypes, kernel32, handle)
        finally:
            kernel32.CloseHandle(handle)
    if sys.platform.startswith("linux"):
        created = _linux_creation_time(pid)
        if created is not None:
            return created
    return _ps_creation_time(pid)


def process_alive(pid, creation_time=None):
    """Probe liveness without signalling the process.

    ``os.kill(pid, 0)`` is not a no-op on Windows: it opens the process with
    ``PROCESS_TERMINATE`` and can report a dead PID as alive while a handle is
    still open. Ask the kernel for the exit code instead. When a recorded
    creation time is present, a reused PID is reported as dead.
    """
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0 or pid > 2**31 - 1:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            pass
        except OSError:
            return False
        if creation_time is not None:
            actual = process_identity(pid)
            if actual is not None:
                try:
                    recorded = int(creation_time)
                except (TypeError, ValueError):
                    return False
                if actual != recorded:
                    return False
        return True
    ctypes, wintypes, kernel32 = _kernel32()
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ctypes.get_last_error() == 5  # access denied means the process exists
    try:
        if creation_time is not None:
            actual = _creation_time(ctypes, wintypes, kernel32, handle)
            if actual is not None and int(creation_time) != actual:
                return False
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == 259  # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def run(argv, cwd, timeout=120, env=None, input_text=None, inherit_env=True, log_root=None, log_secrets=(), cancel=None, *,
        deadline=None, cancel_event=None, cancellation_grace=5, output_limit=32000):
    argv = [python_executable() if a == "{python}" else a for a in argv]
    log_secrets = (*log_secrets, *secrets_from_environ(), *credential_arguments(argv))
    if inherit_env:
        variables = dict(os.environ)
    else:
        allowed = {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "TMPDIR",
                   "USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA", "SYSTEMDRIVE", "HOMEDRIVE", "HOMEPATH"}
        variables = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    variables.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    variables.update(env or {})
    started = time.monotonic()
    local_deadline = started + timeout
    deadline_owns_stop = deadline is not None and float(deadline) <= local_deadline
    if deadline_owns_stop:
        local_deadline = float(deadline)

    def stop():
        if (cancel is not None and cancel()) or (cancel_event is not None and cancel_event.is_set()):
            return "cancelled"
        if time.monotonic() >= local_deadline:
            return "deadline" if deadline_owns_stop else "timeout"
        return None

    input_stream = tempfile.TemporaryFile() if input_text is not None else nullcontext(subprocess.DEVNULL)
    # A file prevents deadlock and unbounded RAM from noisy check commands.
    with input_stream as stdin, tempfile.TemporaryFile() as log:
        if input_text is not None:
            stdin.write(input_text.encode("utf-8"))
            stdin.seek(0)
        stop_reason = stop()
        returncode = None
        if stop_reason is None:
            p = subprocess.Popen(argv, cwd=cwd, env=variables, stdin=stdin, stdout=log,
                                 stderr=subprocess.STDOUT, start_new_session=os.name != "nt",
                                 **background_process_kwargs())
            try:
                while p.poll() is None:
                    stop_reason = stop()
                    if stop_reason:
                        _terminate_owned_process(p, cancellation_grace)
                        break
                    time.sleep(min(0.05, max(0.001, local_deadline - time.monotonic())))
            except BaseException:
                _terminate_owned_process(p, cancellation_grace)
                raise
            returncode = p.returncode
        log.seek(0, 2)
        length = log.tell()
        padding = max((len(secret.encode("utf-8")) for secret in log_secrets), default=0) + 512
        log.seek(max(0, length - output_limit - padding))
        output = log.read().decode("utf-8", errors="replace")
        ref = None
        output = redact(output, log_secrets)[-output_limit:]
        if log_root is not None:
            from .check_logs import store_log
            ref = store_log(log_root, log, log_secrets)
    timed_out = stop_reason in ("deadline", "timeout")
    result = {"argv": redact_argv(argv, log_secrets),
              "code": 130 if stop_reason == "cancelled" else 124 if timed_out else returncode,
            "output": output, "timeout": timed_out,
            "stop_reason": stop_reason, "seconds": round(time.monotonic() - started, 3)}
    if length > output_limit + padding:
        result["output_truncated"] = True
    if stop_reason == "cancelled":
        result["cancelled"] = True
    if ref:
        result["log_ref"] = ref
    return result


def _terminate_owned_process(process, grace):
    """Stop the process tree owned by this invocation, then reap its root."""
    grace = max(0.0, float(grace))
    if process.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                           capture_output=True, check=False, timeout=max(1.0, grace),
                           **background_process_kwargs())
        except (OSError, subprocess.TimeoutExpired):
            process.kill()
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=grace)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    try:
        process.wait(timeout=max(1.0, grace))
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()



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
