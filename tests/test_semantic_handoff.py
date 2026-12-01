import json

import pytest

from vanguard import handoffs
from vanguard.agents import HermesWorker, LocalWorker, continuation_kind


def test_handoff_preserves_verified_state_and_does_not_claim_cli_resume():
    spec = "current specification"
    revision = {"head": "a" * 40, "index_sha256": "b" * 64, "files_sha256": "c" * 64}
    handoff = handoffs.create(
        spec=spec, task_id="task-one", attempt=2,
        criteria=[{"id": "saved", "status": "pass"}],
        verified_revision=revision, changed_artifacts=["src/app.py"],
        blockers=["check-pending"], next_action="rerun-checks",
        capabilities=["files", "terminal"], continuation_kind="fresh_invocation",
    )
    assert handoff["criteria"] == [{"id": "saved", "status": "pass"}]
    assert handoff["verified_revision"] == revision
    assert handoff["changed_artifacts"] == ["src/app.py"]
    assert handoff["blockers"] == ["check-pending"]
    assert handoff["next_action"] == "rerun-checks"
    assert handoff["continuation_kind"] == "fresh_invocation"
    assert len(json.dumps(handoff, ensure_ascii=False).encode()) <= 16 * 1024
    assert "transcript" not in handoff and "secret" not in json.dumps(handoff).lower()


def test_stale_handoff_keeps_current_specification_authoritative():
    handoff = handoffs.create(
        spec="old spec", task_id="task-one", attempt=1, criteria=[],
        verified_revision=None, changed_artifacts=[], blockers=[], next_action="inspect",
        capabilities=[], continuation_kind="local_checkpoint",
    )
    checked = handoffs.validate(handoff, current_spec="new spec", current_revision=None)
    assert checked["stale"] is True
    assert checked["blockers"] == ["stale-spec"]


def test_adapter_continuation_kind_does_not_call_fresh_cli_a_native_resume():
    local = LocalWorker(object())
    opaque_cli = HermesWorker("hermes", "home")
    assert continuation_kind(local) == "local_checkpoint"
    assert continuation_kind(opaque_cli) == "fresh_invocation"
    opaque_cli.supports_native_session_resume = True
    assert continuation_kind(opaque_cli, native_session_id="session-1") == "native_session"


@pytest.mark.parametrize("extra", [
    {"transcript": "untrusted canary"},
    {"criteria": [{"id": "persistence", "status": ["pass"]}]},
    {"attempt": 0},
    {"continuation_kind": "invented-session"},
    {"spec_sha256": "invalid"},
])
def test_saved_handoff_fields_are_validated_before_use(extra):
    handoff = handoffs.create(
        spec="current", task_id="task-one", attempt=1, criteria=[],
        verified_revision=None, changed_artifacts=[], blockers=[], next_action="inspect",
        capabilities=[], continuation_kind="fresh_invocation",
    )
    with pytest.raises(ValueError):
        handoffs.validate({**handoff, **extra}, current_spec="current", current_revision=None)


def test_handoff_is_durable_and_bound_to_run_task_attempt_and_goal(tmp_path):
    store = handoffs.HandoffStore(tmp_path, "0123456789ab")
    spec = "do not persist the example secret"
    goal = "a" * 64
    revision = {"head": "b" * 40, "index_sha256": "c" * 64, "files_sha256": "d" * 64}
    record = handoffs.create(
        spec=spec, goal_sha256=goal, task_id="persist", attempt=2,
        criteria=[{"id": "persistence", "status": "fail"}], verified_revision=revision,
        changed_artifacts=["src/app.py"], blockers=["review-required"], next_action="rerun",
        capabilities=["files"], continuation_kind="fresh_invocation",
    )
    context = {"current_spec": spec, "current_revision": revision, "current_goal_sha256": goal}
    assert store.read("persist", 2, **context) is None
    path = store.save("persist", 2, record, **context)
    assert spec not in path.read_text(encoding="utf-8")
    restored = handoffs.HandoffStore(tmp_path, "0123456789ab").read("persist", 2, **context)
    assert restored["stale"] is False
    assert restored["criteria"] == record["criteria"]
    assert restored["verified_revision"] == revision
    stale = store.read("persist", 2, **{**context, "current_goal_sha256": "e" * 64})
    assert stale["stale"] and "stale-goal" in stale["blockers"]
    with pytest.raises(ValueError, match="identity"):
        handoffs.HandoffStore(tmp_path, "fedcba987654").read("persist", 2, **context)
    with pytest.raises(ValueError, match="identity"):
        store.save("persist", 3, record, **context)
    with pytest.raises(ValueError, match="task"):
        store.read("../persist", 2, **context)
    path.write_bytes(b" " * (handoffs.MAX_BYTES + 1))
    with pytest.raises(ValueError, match="16 KiB"):
        store.read("persist", 2, **context)
