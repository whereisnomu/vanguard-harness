import json

from vanguard import monitor


def test_monitor_emits_only_new_attention_states(monkeypatch, tmp_path):
    snapshots = iter([
        {"runs": [{"run_id": "r", "status": "running", "tasks": {"t": "running"}}]},
        {"runs": [{"run_id": "r", "status": "paused", "tasks": {"t": "paused"}}]},
        {"runs": [{"run_id": "r", "status": "paused", "tasks": {"t": "paused"}}]},
        {"runs": [{"run_id": "r", "status": "failed", "tasks": {"t": "failed"}}]},
    ])
    monkeypatch.setattr(monitor, "snapshot", lambda *args: next(snapshots))
    monkeypatch.setattr(monitor.time, "sleep", lambda seconds: None)
    emitted = []
    monitor.watch(tmp_path, tmp_path, tmp_path, count=4, decisions_only=True, emit=emitted.append)
    assert [json.loads(line)["decisions"][0]["status"] for line in emitted] == ["paused", "failed"]
