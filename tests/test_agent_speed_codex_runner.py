import json

import pytest

from tools import run_agent_speed_codex as live


def test_usage_counts_events_and_keeps_missing_values_unknown():
    events = [
        {"type": "item.completed", "item": {"type": "command_execution"}},
        {"type": "item.completed", "item": {"type": "agent_message"}},
        {"type": "turn.completed", "usage": {"input_tokens": 30, "cached_input_tokens": 10,
                                             "output_tokens": 4}},
    ]
    result = live.usage(["\n".join(map(json.dumps, events))])
    assert result == dict(input_tokens=30, cached_input_tokens=10, output_tokens=4, tool_calls=1)
    assert live.usage(["{}"])["input_tokens"] is None
    assert live.usage([json.dumps(events[-1]), "{}"])["output_tokens"] is None


def test_scenarios_preserve_dependency_and_scope():
    feature = live.scenario("feature")["tasks"]
    assert len(feature) == 3 and feature[1]["depends_on"] == [feature[0]["id"]]
    assert all(t["paths"] == feature[0]["paths"] for t in feature)
    independent = live.scenario("independent")["tasks"]
    assert all(not t["depends_on"] for t in independent)
    assert set(independent[0]["paths"]).isdisjoint(independent[1]["paths"])
    with pytest.raises(KeyError):
        live.scenario("unknown")


@pytest.mark.parametrize("name", live.CASES)
def test_fixture_has_independent_oracle_and_project_lint_settings(tmp_path, name):
    repo = tmp_path / "repo"
    plan = live.fixture(repo, name, tmp_path / "git.jsonl")
    assert plan["name"] == name
    oracle = repo / "acceptance/test_contract.py"
    compile(oracle.read_text(encoding="utf8"), str(oracle), "exec")
    assert all("acceptance/test_contract.py" not in t["paths"] for t in plan["tasks"])
    assert 'select = ["E4", "E7", "E9", "F"]' in (repo / "ruff.toml").read_text(encoding="utf8")
