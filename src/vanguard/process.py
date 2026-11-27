"""Bounded, shell-free subprocess execution; terminate descendants on timeout."""

import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def run(argv, cwd, timeout=120, env=None, input_text=None):
    argv = [sys.executable if a == "{python}" else a for a in argv]
    variables = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    variables.update(env or {})
    started = time.monotonic()
    # A file prevents deadlock and unbounded RAM from noisy check commands.
    with tempfile.TemporaryFile() as log:
        p = subprocess.Popen(argv, cwd=cwd, env=variables,
                             stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
                             stdout=log, stderr=subprocess.STDOUT,
                             start_new_session=os.name != "nt")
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
                               capture_output=True, check=False)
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
    result = run(["git", "-c", "core.quotePath=false", *args], Path(repo), timeout=120)
    if result["code"]:
        raise RuntimeError(f"git {' '.join(args[:3])}: {result['output']}")
    return result["output"].strip()
