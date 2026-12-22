"""Opt-in run budget metadata is durable and resume-safe."""

import copy
import json
import time
from pathlib import Path

import pytest

from vanguard.control_plane import RunEnvelopes, digest


def state():
    return {"run_id": "a" * 12, "base": "b" * 40, "tasks": {"one": {}}}


def make_plan(options=None):
    return {"goal": {}, "spec": "spec", "tasks": [{"id": "one", "paths": ["one.txt"]}],
            **({"control_plane": options} if options is not None else {})}


def test_absent_budget_keeps_legacy_envelope_hash():
    envelope = RunEnvelopes(Path("."), make_plan(), {}, 120)
    actual = envelope.build(state())
    legacy_shape = {"version": 1, "tasks": actual["tasks"]}
    assert actual == legacy_shape
    assert digest(actual) == digest(legacy_shape)


@pytest.mark.parametrize("options", [
    {"run_budget_seconds": 0}, {"run_budget_seconds": 604801},
    {"cancellation_grace_seconds": -1}, {"cancellation_grace_seconds": 61},
    {"run_budget_seconds": True},
])
def test_invalid_run_budget_is_rejected(options):
    with pytest.raises(ValueError, match="run_budget_seconds|cancellation_grace_seconds"):
        RunEnvelopes(Path("."), make_plan(options), {}, 120).build(state())


def test_opt_in_budget_is_versioned_and_resume_rejects_changed_expiry(tmp_path, monkeypatch):
    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "1")
    original = state()
    plan = make_plan({"run_budget_seconds": 120, "cancellation_grace_seconds": 5})
    expiry = time.time() + 100
    original["run_budget"] = {"version": 1, "run_budget_seconds": 120, "expires_at": expiry}
    first = RunEnvelopes(tmp_path, plan, {}, 120)
    first.initialize(original, resume=False)
    saved = json.loads(first.path.read_text(encoding="utf-8"))
    assert saved["run_budget"]["version"] == 1
    assert saved["run_budget"]["expires_at"] == expiry

    resumed = copy.deepcopy(original)
    resumed["run_budget"]["expires_at"] += 1
    with pytest.raises(ValueError, match="expiry|budget"):
        RunEnvelopes(tmp_path, plan, {}, 120).initialize(resumed, resume=True)


def test_budget_binding_survives_without_task_dispatch_policy(tmp_path, monkeypatch):
    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "0")
    original = state()
    plan = make_plan({"run_budget_seconds": 120})
    expiry = time.time() + 100
    original["run_budget"] = {"version": 1, "run_budget_seconds": 120, "expires_at": expiry}
    envelope = RunEnvelopes(tmp_path, plan, {}, 120)
    envelope.initialize(original, resume=False)
    assert envelope.tasks == {}
    assert not envelope.path.exists()
    assert (tmp_path / "run-budget-contract.json").is_file()
    RunEnvelopes(tmp_path, plan, {}, 120).initialize(original, resume=True)
    altered = copy.deepcopy(original)
    altered["run_budget"]["expires_at"] += 1
    with pytest.raises(ValueError, match="expiry|budget"):
        RunEnvelopes(tmp_path, plan, {}, 120).initialize(altered, resume=True)
