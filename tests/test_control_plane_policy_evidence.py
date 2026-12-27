"""Policy and evidence through the ordinary CLI with a stub model."""

import json

import pytest

from test_continuation import call, make_project
from test_runner import contract, task
from vanguard import cli
from vanguard.agents import LocalWorker
from vanguard.dispatch_evidence import DispatchJournal

MARKER = "SYNTHETIC-SENSITIVE-MARKER"


def records(root):
    path = root / "dispatch.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def state(root):
    return json.loads((root / "state.json").read_text(encoding="utf-8"))


@pytest.fixture
def launch(tmp_path, monkeypatch):
    repo = make_project(tmp_path)
    root = tmp_path / "run"
    path = tmp_path / "plan.json"
    plan = contract([task("one")])
    plan["tasks"][0]["prompt"] += " " + MARKER
    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "1")

    def run(client, *, max_turns=24, max_sessions=8):
        path.write_text(json.dumps(plan), encoding="utf-8")
        monkeypatch.setattr(cli, "worker_for", lambda *args: LocalWorker(
            client, max_turns=max_turns, max_sessions=max_sessions, context_tokens=32768))
        return cli.main(["run", str(path), "--repo", str(repo), "--run-dir", str(root),
                         "--profile", "lmstudio"])

    return run, root, plan


class Client:
    model = "fixture"

    def __init__(self, root, replies):
        self.root = root
        self.replies = iter(replies)
        self.before = []

    def complete(self, messages, tools):
        self.before.append(records(self.root))
        reply = next(self.replies)
        if isinstance(reply, Exception):
            raise reply
        return reply


def priced(price):
    return {"prompt_tokens": 1, "completion_tokens": 0, "cost_usd": price, "extra": MARKER}


def test_decision_is_durable_before_model_and_tool_dispatch(launch, monkeypatch):
    run, root, _ = launch
    client = Client(root, [(call("write_file", path="one.txt", content="ok"), priced(0)),
                           ({"content": MARKER}, {"prompt_tokens": 4, "completion_tokens": 2})])
    tool_before = []
    dispatch = LocalWorker.dispatch

    def observed(self, *args):
        tool_before.append(records(root)[-1])
        return dispatch(self, *args)

    monkeypatch.setattr(LocalWorker, "dispatch", observed)
    assert run(client) == 0
    assert len(client.before) == 2
    for rows in client.before + [tool_before]:
        decision = rows[-1] if rows else {}
        operation = "tool" if rows is tool_before else "model"
        assert (decision.get("kind"), decision.get("operation"), decision.get("decision")) == (
            "decision", operation, "allow")
        assert decision["attempt"] == decision["policy_version"] == 1
        assert decision["scope"]["envelope_sha256"] == state(root)["tasks"]["one"]["envelope_sha256"]
    model_results = [next(row for row in records(root) if row["kind"] == "result"
                          and row["correlation_id"] == rows[-1]["correlation_id"])
                     for rows in client.before]
    assert [(r["cost_usd"], r["usage_complete"], r["price_reported"]) for r in model_results] == [
        (0, True, True), (None, True, False)]
    totals = cli.usage_report(root)["dispatch_cost"]
    assert totals == state(root)["dispatch_cost"] == {
        "known_usd": 0, "known_calls": 1, "unknown_calls": 1,
        "complete": False, "journal_write_failed": False}
    assert MARKER not in (root / "dispatch.jsonl").read_text(encoding="utf-8")


@pytest.mark.parametrize("mode", ["scope", "unknown_tool", "unselected_tool", "review", "cost", "journal_failure"])
def test_denied_review_and_unrecorded_actions_are_not_dispatched(launch, monkeypatch, mode):
    run, root, plan = launch
    reply = call("write_file", path=f"{MARKER}.txt", content=MARKER)
    operation, decision, reason = "tool", "deny", "outside_scope"
    if mode == "review":
        plan["risk_review"] = {"risk": "moderate", "human_gate_required": True}
        operation, decision, reason = "worker", "review_required", "risk_or_data_review"
    elif mode == "cost":
        plan["control_plane"] = {"max_cost": 0}
        operation, reason = "model", "cost_budget_reached"
    elif mode == "unknown_tool":
        reply = call(MARKER)
    elif mode == "unselected_tool":
        plan["tasks"][0].update(skills=["cli-anything"], classification={
            "intent": "implement", "domain": "files", "rationale": "Create requested artifact",
            "confidence": 1, "tools": [], "unavailable": [],
        })
        reply = call("cli_anything_catalog", action="list")
    elif mode == "journal_failure":
        operation = "model"
        append = DispatchJournal.append

        def unavailable(fd):
            raise OSError("fixture write error")

        def fail_write(self, row):
            if row.get("operation") == "model":
                with monkeypatch.context() as patch:
                    patch.setattr("vanguard.dispatch_evidence.os.fsync", unavailable)
                    return append(self, row)
            return append(self, row)

        monkeypatch.setattr(DispatchJournal, "append", fail_write)

    def forbidden(*args):
        pytest.fail("blocked tool was dispatched")

    monkeypatch.setattr(LocalWorker, "dispatch", forbidden)
    client = Client(root, [(reply, {})])
    assert run(client) == 1
    assert state(root)["tasks"]["one"]["status"] == "failed"
    actions = [row for row in records(root) if row.get("operation") == operation]
    if mode == "journal_failure":
        assert state(root)["dispatch_cost"]["journal_write_failed"]
        assert not any(row["kind"] == "result" and row["correlation_id"] == actions[-1]["correlation_id"]
                       for row in records(root))
    else:
        row, = actions
        assert (row["decision"], row["reason"]) == (decision, reason)
    if mode == "unselected_tool":
        envelope = json.loads((root / "envelope.json").read_text(encoding="utf-8"))
        assert "cli_anything_catalog" not in envelope["tasks"]["one"]["allowed_tools"]
        assert row["tool"] == "cli_anything_catalog"
    assert len(client.before) == (1 if operation == "tool" else 0)
    assert MARKER not in (root / "dispatch.jsonl").read_text(encoding="utf-8")


@pytest.mark.parametrize("retry", [False, True])
def test_resume_keeps_prior_cost_without_replaying_it(launch, monkeypatch, retry):
    run, root, _ = launch
    first = Client(root, [(call("write_file", path="one.txt", content="ok"), priced(0.25)),
                          OSError("fixture pause")])
    assert run(first) == 75
    old = records(root)
    replies = [(call("write_file", path="one.txt", content="ok"), priced(0.5))] if retry else []
    replies.append(({"content": "done"}, {"cost_usd": 0.1}))
    new = Client(root, replies)
    monkeypatch.setattr(cli, "worker_for", lambda *args: LocalWorker(new))
    monkeypatch.delenv("VANGUARD_CONTROL_PLANE")
    assert cli.main(["resume", str(root), *(["--retry-failed"] if retry else [])]) == 0
    current = records(root)
    assert current[:len(old)] == old
    models = [row for row in current if row.get("operation") == "model"]
    assert [m["attempt"] for m in models] == ([1, 1, 2, 2] if retry else [1, 1, 1])
    assert len({row["correlation_id"] for row in models}) == len(models)
    cost = cli.usage_report(root)["dispatch_cost"]
    assert cost["known_usd"] == (0.75 if retry else 0.25)
    assert cost["unknown_calls"] == 2 and not cost["complete"]


def test_unknown_cost_requires_review_before_next_billable_dispatch(launch):
    run, root, plan = launch
    plan["control_plane"] = {"max_cost": 2}
    client = Client(root, [(call("write_file", path="one.txt", content="ok"), {})])
    assert run(client) == 1
    assert len(client.before) == 1
    row = [item for item in records(root) if item.get("operation") == "model"][-1]
    assert (row["decision"], row["reason"]) == ("review_required", "cost_incomplete")
    assert state(root)["dispatch_cost"]["known_usd"] is None


def test_flag_off_uses_legacy_dispatch_and_resume(launch, monkeypatch):
    run, root, _ = launch
    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "0")
    client = Client(root, [(call("write_file", path="one.txt", content="ok"), {}),
                           ({"content": "done"}, {})])
    assert run(client) == 0
    assert client.before == [[], []]
    assert cli.main(["resume", str(root)]) == 0
    assert not (root / "dispatch.jsonl").exists()
    assert "dispatch_cost" not in cli.usage_report(root)
