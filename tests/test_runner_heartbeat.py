"""Controller heartbeat behavior with real futures and disposable Git repositories."""
import json
from concurrent.futures import FIRST_COMPLETED, wait as real_wait
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event

import pytest
from test_continuation import call, make_project, plan as continuation_plan
from test_runner import contract, task, worker

from vanguard import runner, storage
from vanguard.agents import LocalWorker
from vanguard.process import git


class VirtualWait:
    def __init__(self, monkeypatch, run_dir, finish_at):
        self.root = run_dir
        self.finish_at = finish_at
        self.release = {tid: Event() for tid in finish_at}
        self.now = 0
        self.calls = 0
        self.observed = {}
        monkeypatch.setattr(runner, "wait", self.wait)
        monkeypatch.setattr(runner, "monotonic", lambda: self.now, raising=False)

    def snapshot(self, tid):
        path = self.path(tid)
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def path(self, tid):
        return self.root / "worker-heartbeats" / f"{tid}-1.json"

    def hold(self, tid):
        if not self.release[tid].wait(15):
            raise AssertionError(f"Controller never released {tid}")

    def worker(self, task, directory, context):
        self.hold(task["id"])
        return worker(task, directory, context)

    def wait(self, active, timeout=None, *, return_when):
        assert return_when == FIRST_COMPLETED
        self.calls += 1
        assert self.calls <= 40, "Fixture exceeded its virtual waiting window"
        self.observed[self.now] = {tid: self.snapshot(tid) for tid in self.finish_at}
        # Baseline's unbounded wait goes straight to completion, rather than hanging.
        next_finish = min(self.finish_at[task["id"]] for task in active.values())
        self.now = next_finish if timeout is None else min(next_finish, self.now + timeout)
        releasing = {f for f, task in active.items() if self.finish_at[task["id"]] <= self.now}
        for future in releasing:
            self.release[active[future]["id"]].set()
        if releasing:
            done, pending = real_wait(releasing, timeout=15)
            assert not pending, "Released fixture worker did not return"
        else:
            done = set()
        return done, set(active) - done


def test_waiting_worker_snapshots_at_5_and_10_seconds(tmp_path, monkeypatch):
    repo = make_project(tmp_path)
    root = tmp_path / "control" / "runs" / "one"
    clock = VirtualWait(monkeypatch, root, {"one": 11})
    result = runner.Orchestrator(repo, contract([task("one")]), root, worker=clock.worker).execute()
    assert result["status"] == "complete"
    phases = [(second, shots["one"]["phase"]) for second, shots in clock.observed.items() if shots["one"]]
    assert phases == [(5, "waiting_worker"), (10, "waiting_worker")], (
        "missing waiting_worker snapshots at virtual seconds 5 and 10"
    )


def assert_snapshot(value, result, tid, phase, sequence):
    assert value is not None, "Expected an on-disk heartbeat snapshot"
    assert value == {"run_id": result["run_id"], "task_id": tid, "attempt": 1, "phase": phase,
                     "sequence": sequence, "observed_at_utc": value["observed_at_utc"]}
    assert type(value["attempt"]) is type(value["sequence"]) is int
    observed = datetime.fromisoformat(value["observed_at_utc"])
    assert observed.utcoffset() == timedelta(0)


def test_parallel_attempts_and_completion_at_tick_boundary(tmp_path, monkeypatch):
    repo = make_project(tmp_path)
    root = tmp_path / "control" / "runs" / "parallel"
    clock = VirtualWait(monkeypatch, root, {"short": 10, "long": 16})
    published = []
    real_save = runner.save_json

    def record(path, snapshot):
        real_save(path, snapshot)
        if Path(path).parent.name == "worker-heartbeats":
            published.append((clock.now, snapshot["task_id"], snapshot["phase"], snapshot["sequence"]))

    monkeypatch.setattr(runner, "save_json", record)
    result = runner.Orchestrator(repo, contract([task("short"), task("long")]), root,
                                 worker=clock.worker, max_workers=2).execute()

    assert result["status"] == "complete"
    assert sorted(event for event in published if event[0] == 5) == [
        (5, "long", "waiting_worker", 1), (5, "short", "waiting_worker", 1),
    ]
    assert [event for event in published if event[0] > 5] == [
        (10, "short", "future_completed", 2), (10, "long", "waiting_worker", 2),
        (15, "long", "waiting_worker", 3), (16, "long", "future_completed", 4),
    ]
    for tid in ("short", "long"):
        assert_snapshot(clock.observed[5][tid], result, tid, "waiting_worker", 1)
        assert (Path(result["integration_path"]) / f"{tid}.txt").read_text() == "ok"
    assert_snapshot(clock.snapshot("short"), result, "short", "future_completed", 2)
    assert_snapshot(clock.snapshot("long"), result, "long", "future_completed", 4)
    assert clock.observed[10]["short"] == clock.observed[15]["short"] == clock.snapshot("short")
    assert set(tmp_path.rglob("worker-heartbeats")) == {root / "worker-heartbeats"}
    assert set((root / "worker-heartbeats").iterdir()) == {clock.path("short"), clock.path("long")}


@pytest.mark.parametrize("raises", [False, True], ids=["success", "worker-exception"])
def test_immediate_completion_has_only_terminal_snapshot(tmp_path, monkeypatch, raises):
    repo = make_project(tmp_path)
    root = tmp_path / "control" / "runs" / "immediate"
    clock = VirtualWait(monkeypatch, root, {"one": 0})

    def immediate(task, directory, context):
        clock.hold(task["id"])
        if raises:
            raise RuntimeError("fixture worker failed")
        return worker(task, directory, context)

    result = runner.Orchestrator(repo, contract([task("one")]), root, worker=immediate).execute()
    assert clock.now == 0
    assert_snapshot(clock.snapshot("one"), result, "one", "future_completed", 1)
    assert result["status"] == ("failed" if raises else "complete")
    if raises:
        assert result["tasks"]["one"]["error"] == "fixture worker failed"


@pytest.mark.parametrize("raises", [False, True], ids=["success", "worker-exception"])
def test_failed_atomic_replace_preserves_snapshot_and_worker_outcome(tmp_path, monkeypatch, raises):
    repo = make_project(tmp_path)
    root = tmp_path / "control" / "runs" / "replace-failure"
    clock = VirtualWait(monkeypatch, root, {"one": 16})
    destination = clock.path("one")
    real_replace = storage.os.replace
    replacements = []

    def replace(source, target):
        if Path(target) == destination:
            old_bytes = destination.read_bytes() if destination.exists() else None
            old_mtime = destination.stat().st_mtime_ns if old_bytes is not None else None
            candidate = json.loads(Path(source).read_text(encoding="utf-8"))
            replacements.append((clock.now, old_bytes, old_mtime, candidate))
            if clock.now in (10, 16):
                raise OSError("fixture heartbeat replacement failed")
        real_replace(source, target)

    def run_worker(task, directory, context):
        if raises:
            clock.hold(task["id"])
            raise RuntimeError("original worker exception")
        return clock.worker(task, directory, context)

    monkeypatch.setattr(storage.os, "replace", replace)
    result = runner.Orchestrator(repo, contract([task("one")]), root, worker=run_worker).execute()

    assert [(second, value["phase"], value["sequence"]) for second, _, _, value in replacements] == [
        (5, "waiting_worker", 1), (10, "waiting_worker", 2), (15, "waiting_worker", 2),
        (16, "future_completed", 3),
    ]
    assert replacements[0][1:3] == (None, None)
    assert replacements[1][1:3] == replacements[2][1:3]  # Failed tick changed neither bytes nor mtime.
    assert clock.observed[10]["one"] == clock.observed[5]["one"]
    assert (destination.read_bytes(), destination.stat().st_mtime_ns) == replacements[-1][1:3]
    assert set(destination.parent.iterdir()) == {destination}  # No stranded temporary file.
    assert_snapshot(clock.snapshot("one"), result, "one", "waiting_worker", 2)
    if raises:
        assert result["status"] == "failed"
        assert result["tasks"]["one"]["error"] == "original worker exception"
    else:
        assert result["status"] == "complete"
        assert result["tasks"]["one"]["worker"] == {"summary": "fixture worker; no LLM"}
        assert (Path(result["integration_path"]) / "one.txt").read_text() == "ok"
        assert [check["code"] for check in result["integration_checks"]] == [0]


class ScriptedClient:
    model = "synthetic"
    max_tokens = 100

    def __init__(self, *replies, hold=None):
        self.replies = iter(replies)
        self.hold = hold

    def complete(self, messages, tools=None):
        if self.hold is not None:
            self.hold()
            self.hold = None
        return next(self.replies), {}


@pytest.mark.parametrize("snapshot_state", ["missing", "corrupt", "stale"])
def test_snapshot_state_never_controls_pause_or_resume(tmp_path, monkeypatch, snapshot_state):
    repo = make_project(tmp_path)
    root = tmp_path / "control" / "runs" / "resume"
    plan = continuation_plan()
    clock = VirtualWait(monkeypatch, root, {"artifact": 6})
    first = ScriptedClient(call("write_file", path="result.txt", content="ready"),
                           hold=lambda: clock.hold("artifact"))
    paused = runner.Orchestrator(repo, plan, root, worker=LocalWorker(first, max_turns=1, max_sessions=1)).execute()
    assert paused["status"] == "paused"
    snapshot = clock.snapshot("artifact")
    assert snapshot is not None
    assert_snapshot(snapshot, paused, "artifact", "future_completed", 2)
    path = clock.path("artifact")
    if snapshot_state == "missing":
        path.unlink()
    elif snapshot_state == "corrupt":
        path.write_text('{"phase": "future_completed",', encoding="utf-8")
    else:
        snapshot["observed_at_utc"] = "2000-01-01T00:00:00+00:00"
        path.write_text(json.dumps(snapshot), encoding="utf-8")

    # The virtual observer is not part of resume: it would itself read the corrupt fixture file.
    monkeypatch.setattr(runner, "wait", real_wait)
    client = ScriptedClient(call("run_check", index=0), {"role": "assistant", "content": "Verified"})
    final = runner.Orchestrator(repo, plan, root, resume=True, worker=LocalWorker(client)).execute()
    assert final["status"] == "complete"
    assert final["tasks"]["artifact"]["path"] == paused["tasks"]["artifact"]["path"]
    assert final["tasks"]["artifact"]["attempt"] == 1
    assert (Path(final["integration_path"]) / "result.txt").read_text() == "ready"
    assert_snapshot(clock.snapshot("artifact"), final, "artifact", "future_completed",
                    3 if snapshot_state == "stale" else 1)


def test_120_virtual_seconds_then_local_context_rollover_and_integration(tmp_path, monkeypatch):
    repo = make_project(tmp_path)
    original_head = git(repo, "rev-parse", "HEAD")
    root = tmp_path / "control" / "runs" / "synthetic"
    clock = VirtualWait(monkeypatch, root, {"artifact": 121})
    client = ScriptedClient(call("write_file", path="result.txt", content="ready"),
                            call("save_progress", done="Artifact created", next_step="Run check 0",
                                 decisions=[], open_questions=[]),
                            call("run_check", index=0), {"role": "assistant", "content": "Verified"},
                            hold=lambda: clock.hold("artifact"))
    result = runner.Orchestrator(repo, continuation_plan(), root,
                                 worker=LocalWorker(client, max_turns=2, max_sessions=4)).execute()

    assert clock.now == 121
    assert list(clock.observed) == list(range(0, 121, 5))
    assert clock.observed[0]["artifact"] is None
    for sequence, second in enumerate(range(5, 121, 5), start=1):
        assert_snapshot(clock.observed[second]["artifact"], result, "artifact", "waiting_worker", sequence)
    assert_snapshot(clock.snapshot("artifact"), result, "artifact", "future_completed", 25)
    assert result["status"] == "complete"
    assert result["tasks"]["artifact"]["worker"]["context_sessions"] >= 2
    assert (Path(result["integration_path"]) / "result.txt").read_text() == "ready"
    assert [check["code"] for check in result["integration_checks"]] == [0]
    assert git(repo, "rev-parse", "HEAD") == original_head
    assert git(repo, "status", "--porcelain") == ""
