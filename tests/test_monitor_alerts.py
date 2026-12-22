import json

from vanguard import monitor


def test_alerts_are_deduplicated_and_cleared(monkeypatch, tmp_path):
    running = {"runs": [{"run_id": "r", "status": "running", "tasks": {"t": "running"},
                         "progress": {"workers": {"t": {"repeated_calls": 3, "stagnant_sessions": 2}}}}]}
    clean = {"runs": []}
    snapshots = iter([running, running, clean])
    monkeypatch.setattr(monitor, "snapshot", lambda *args: next(snapshots))
    monkeypatch.setattr(monitor.time, "sleep", lambda seconds: None)
    emitted = []
    monitor.watch(tmp_path, tmp_path, tmp_path, count=3, alerts_only=True, emit=emitted.append)
    events = [json.loads(line) for line in emitted]
    assert {a["code"] for a in events[0]["raised"]} == {"repeated_tool_call", "stagnant_contexts"}
    assert len(events[1]["cleared"]) == 2
    assert len(events) == 2
    assert "args" not in str(events)
