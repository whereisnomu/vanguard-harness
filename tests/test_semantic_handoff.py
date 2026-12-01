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
