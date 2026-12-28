import json

import pytest

from tools.benchmark_agent_speed import BASE, verify


def test_recorded_baseline_has_no_live_usage():
    data = json.loads(BASE.read_text())
    verify(data)
    row = data["samples"]["feature"]["rows"][0]
    assert row["planned_sessions"] == 3
    assert row["sessions"] is None
    row["input_tokens"] = 0
    with pytest.raises(ValueError, match="live Codex"):
        verify(data)


def test_require_revision():
    data = json.loads(BASE.read_text())
    data["revision"] = ""
    with pytest.raises(ValueError, match="revision"):
        verify(data)
