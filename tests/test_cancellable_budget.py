import os
import subprocess
import sys
import threading
import time

from vanguard.process import run
from vanguard.run_budget import RunBudget


def test_budget_does_not_regain_time_after_restart_or_clock_rollback():
    state = RunBudget.start(20, wall_time=1000, monotonic=lambda: 50).snapshot()
    state["remaining_seconds"] = 12

    resumed = RunBudget.resume(state, wall_time=995, monotonic=lambda: 2)

    assert resumed.blocker == "clock_moved_backwards"
    assert resumed.remaining() <= 12


def test_process_deadline_kills_owned_descendant_within_grace(tmp_path):
    child_pid = tmp_path / "child.pid"
    script = (
        "import subprocess,sys,time,pathlib; "
        "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); "
        "pathlib.Path(sys.argv[1]).write_text(str(p.pid)); time.sleep(60)"
    )
    started = time.monotonic()
    result = run([sys.executable, "-c", script, str(child_pid)], tmp_path,
                 deadline=time.monotonic() + 0.3, cancellation_grace=5)
    elapsed = time.monotonic() - started

    assert result["stop_reason"] == "deadline"
    assert result["code"] == 124
    assert child_pid.exists()
    pid = int(child_pid.read_text())
    if os.name == "nt":
        probe = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True)
        alive = str(pid) in probe.stdout
    else:
        try:
            os.kill(pid, 0)
            alive = True
        except ProcessLookupError:
            alive = False
    assert not alive
    assert elapsed <= 6


def test_legacy_process_result_shape_is_preserved(tmp_path):
    result = run([sys.executable, "-c", "print('ok')"], tmp_path)
    assert result["output"].strip() == "ok"
    assert result["code"] == 0
    assert result["stop_reason"] is None


def test_large_stdin_does_not_prevent_cancellation(tmp_path):
    stop = threading.Event()
    timer = threading.Timer(0.25, stop.set)
    timer.start()
    try:
        result = run([sys.executable, "-c", "import time; time.sleep(3)"], tmp_path,
                     input_text="x" * 512_000, cancel_event=stop, cancellation_grace=1)
    finally:
        timer.cancel()
    assert result["stop_reason"] == "cancelled"
    assert result["seconds"] < 2.5


def test_expired_deadline_does_not_spawn(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: calls.append(args))
    result = run([sys.executable, "-c", "pass"], tmp_path, deadline=time.monotonic() - 0.1)
    assert result["stop_reason"] == "deadline"
    assert calls == []


def test_checkpoint_records_advanced_clock():
    clock = [10.0]
    budget = RunBudget.start(20, wall_time=1000, monotonic=lambda: clock[0])
    clock[0] += 8
    snapshot = budget.snapshot()
    resumed = RunBudget.resume(snapshot, wall_time=1004)
    assert resumed.blocker == "clock_moved_backwards"
    assert resumed.remaining() <= 12
