import itertools
from pathlib import Path

import pytest

from vanguard import obscura_search
from vanguard.cli import worker_for
from vanguard.contracts import ContractError, validate
from vanguard.control_plane import RunEnvelopes


@pytest.mark.parametrize("enabled,role,consent", list(itertools.product(
    (False, True), ("implementer", "researcher"), (False, True)
)))
def test_cli_worker_advertises_search_only_with_all_three_gates(tmp_path, enabled, role, consent):
    class Model:
        def complete(self, messages, tools):
            advertised.extend(schema["function"]["name"] for schema in tools)
            raise StopIteration

    advertised = []
    worker = worker_for(
        {"backend": "local"}, {"web_search": {"enabled": enabled}},
        tmp_path, context_tokens=65536,
    )
    worker.client = Model()
    task = {"id": "test", "title": "Test", "prompt": "Test", "role": role, "paths": ["test.txt"],
            "checks": [["test"]], "web_search": consent}
    with pytest.raises(StopIteration):
        worker(task, tmp_path, {
            "spec": "Test",
            "run_dir": str(tmp_path),
            "skills_root": Path(".agents/skills"),
        })
    assert ("web_search" in advertised) is (enabled and role == "researcher" and consent)


@pytest.mark.parametrize("enabled,role,consent", list(itertools.product(
    (False, True), ("implementer", "researcher"), (False, True)
)))
def test_run_envelope_tool_allowlist_uses_the_same_three_gates(tmp_path, enabled, role, consent):
    task = {"id": "search", "title": "Search", "prompt": "Search", "role": role,
            "paths": ["result.txt"], "checks": [["test"]], "web_search": consent}
    plan = {"goal": {"objective": "Search"}, "spec": "Search", "tasks": [task]}
    state = {"run_id": "0123456789ab", "base": "a" * 40, "tasks": {"search": {}}}
    envelope = RunEnvelopes(tmp_path, plan, {role: {"backend": "local"}}, 120,
                            web_search_enabled=enabled).build(state)["tasks"]["search"]

    assert ("web_search" in envelope["allowed_tools"]) is (enabled and role == "researcher" and consent)


@pytest.mark.parametrize("consent", ["true", 1, None, {}])
def test_task_permission_requires_a_json_boolean(consent):
    task = {"id": "test", "title": "Test", "prompt": "Test", "role": "researcher", "paths": ["test.txt"],
            "checks": [["test"]], "web_search": consent}
    plan = {"version": 1, "name": "Test", "spec": "Test", "tasks": [task], "integration_checks": [["test"]]}
    with pytest.raises(ContractError, match="web_search must be a boolean"):
        validate(plan)


def test_operator_permission_requires_a_toml_boolean(tmp_path):
    with pytest.raises(ValueError, match="enabled must be a boolean"):
        worker_for({"backend": "local"}, {"web_search": {"enabled": "true"}}, tmp_path)


@pytest.mark.parametrize("args", [
    None, [], {}, {"query": ""}, {"query": "q\nq"}, {"query": "\ud800"}, {"query": "x" * 257},
    {"query": "q", "num_results": True}, {"query": "q", "num_results": 11},
    {"query": "q", "num_results": 0}, {"query": "q", "endpoint": "secret"},
])
def test_malformed_arguments_are_rejected_before_adapter(tmp_path, monkeypatch, args):
    monkeypatch.setattr(obscura_search, "web_search", lambda *_: pytest.fail("adapter called"))
    worker = worker_for({"backend": "local"}, {"web_search": {"enabled": True}}, tmp_path)
    task = {"role": "researcher", "web_search": True}
    assert not worker.tool_in_scope("web_search", args, task, tmp_path)
    with pytest.raises(ValueError, match="^web_search_invalid_arguments$"):
        worker.dispatch("web_search", args, task, tmp_path, {})


def test_disabled_and_exhausted_calls_never_reach_adapter(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(obscura_search, "web_search", lambda *args: calls.append(args))
    monkeypatch.setenv("OBSCURA_CDP_ENDPOINT", "ws://localhost:9222/browser/example")
    enabled = worker_for({"backend": "local"}, {"web_search": {"enabled": True}}, tmp_path)
    disabled = worker_for({"backend": "local"}, {}, tmp_path)
    args = {"query": "fixture"}
    allowed = {"role": "researcher", "web_search": True}
    for worker, task in ((disabled, allowed), (enabled, {"role": "implementer", "web_search": True}),
                         (enabled, {"role": "researcher", "web_search": False})):
        assert not worker.tool_in_scope("web_search", args, task, tmp_path)
        with pytest.raises(ValueError, match="^web_search_disabled$"):
            worker.dispatch("web_search", args, task, tmp_path, {})
    assert not calls
    for _ in range(3):
        enabled.dispatch("web_search", args, allowed, tmp_path, {})
    with pytest.raises(ValueError, match="^web_search_budget_exhausted$"):
        enabled.dispatch("web_search", args, allowed, tmp_path, {})
    assert calls == [("ws://localhost:9222/browser/example", "fixture", 10)] * 3
