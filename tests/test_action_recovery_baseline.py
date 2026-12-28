"""Characterize the existing durable session recovery boundaries."""

import hashlib
import json

import pytest

from vanguard.sessions import Session, UncertainAction


def make_session(tmp_path):
    directory = tmp_path / "worktree"
    directory.mkdir()
    return Session({"id": "task"}, directory, {"run_dir": str(tmp_path / "run"), "spec": "test"}, [])


def test_completed_write_can_be_reconciled_without_repeating_it(tmp_path):
    session = make_session(tmp_path)
    call = {"id": "call-1", "function": {"name": "write_file", "arguments": json.dumps(
        {"path": "output.txt", "content": "saved"})}}
    session.start_tool(call, after=hashlib.sha256(b"saved").hexdigest())
    (session.directory / "output.txt").write_text("saved", encoding="utf-8")
    session.recover()
    assert session.data["inflight"] is None
    assert session.data["events"][-1]["result"]["recovered"] is True


def test_interrupted_check_requires_inspection(tmp_path):
    session = make_session(tmp_path)
    session.start_tool({"id": "call-2", "function": {"name": "run_check", "arguments": "{}"}})
    with pytest.raises(UncertainAction):
        session.recover()
    assert session.data["inflight"] is not None
