"""Adversarial checks at the CLI, worker adapter, and durable evidence boundaries."""

import json

import pytest

from test_continuation import call, make_project
from test_control_plane_policy_evidence import Client, priced, records, state
from test_control_plane_policy_evidence import launch as launch
from test_runner import contract, task
from vanguard import cli
from vanguard.agents import LocalWorker
from vanguard.dispatch_evidence import DispatchJournal
from vanguard.reconciliation import reconcile

MARKER = "SYNTHETIC-P1-EVALUATION"
P0_ARTIFACTS = ("run-envelope.json", "control-plane.jsonl")
P1_ARTIFACTS = ("envelope.json", "dispatch.jsonl")


def assert_redacted(root, *, enabled=True):
    for name in P0_ARTIFACTS + (P1_ARTIFACTS if enabled else ()):
        contents = (root / name).read_text(encoding="utf-8")
        assert MARKER not in contents
        assert "SYNTHETIC-SENSITIVE-MARKER" not in contents


@pytest.mark.parametrize("case", ["outside_scope", "private", "link", "json", "array", "boolean_index"])
def test_tool_denials_are_durable_and_precede_dispatch(launch, monkeypatch, case):
    run, root, plan = launch
    reply = call("read_file", path=f"{MARKER}.txt")
    if case == "private":
        # Scope is metadata. Put the marker only in the model's arguments.
        plan["tasks"][0]["paths"] = [".env.fixture"]
        reply = call("read_file", path=".env.fixture", extra=MARKER)
    elif case == "link":
        reply = call("read_file", path="one.txt", extra=MARKER)
        target = root.parent / "project" / "README.md"
        try:
            (root.parent / "link-probe").symlink_to(target)
        except OSError as error:
            pytest.skip(f"File symlinks unavailable: {error}")

        def create_link():
            directory = root / "workers" / "one-1"
            (directory / "one.txt").symlink_to(target)

        original = Client.complete

        def complete(self, messages, tools):
            create_link()
            return original(self, messages, tools)

        monkeypatch.setattr(Client, "complete", complete)
    elif case in ("json", "array"):
        raw = f'{{"{MARKER}"' if case == "json" else json.dumps([MARKER])
        reply["tool_calls"][0]["function"]["arguments"] = raw
    elif case == "boolean_index":
        reply = call("run_check", index=True, extra=MARKER)

    dispatched = []
    monkeypatch.setattr(LocalWorker, "dispatch", lambda *args: dispatched.append(args))
    client = Client(root, [(reply, priced(0))])
    assert run(client) == 1
    assert state(root)["tasks"]["one"]["status"] == "failed"
    denied, = [row for row in records(root) if row.get("operation") == "tool"]
    assert (denied["decision"], denied["reason"]) == ("deny", "outside_scope")
    assert [row for row in records(root) if row["correlation_id"] == denied["correlation_id"]] == [denied]
    assert len(client.before) == 1
    assert dispatched == []
    assert_redacted(root)


@pytest.mark.parametrize("failure", ["unknown_cost", "decision_sync"])
def test_uncertain_billable_evidence_stops_further_model_calls(launch, monkeypatch, failure):
    run, root, plan = launch
    plan["control_plane"] = {"max_cost": 2, "max_retries": 1}
    if failure == "decision_sync":
        append = DispatchJournal.append

        def unavailable(_fd):
            raise OSError(MARKER)

        def append_with_failure(self, row):
            if row.get("operation") != "model":
                return append(self, row)
            with monkeypatch.context() as patch:
                patch.setattr("vanguard.dispatch_evidence.os.fsync", unavailable)
                return append(self, row)

        monkeypatch.setattr(DispatchJournal, "append", append_with_failure)

    client = Client(root, [(call("write_file", path="one.txt", content="ok"), {})])
    assert run(client) == 1
    model_rows = [row for row in records(root) if row.get("operation") == "model"]
    if failure == "decision_sync":
        decision, = model_rows
        assert decision["decision"] == "allow"
        assert [row for row in records(root) if row["correlation_id"] == decision["correlation_id"]] == [decision]
        assert state(root)["dispatch_cost"]["journal_write_failed"] is True
        report = reconcile(root)
        assert report["decision"] == "human_review"
        assert {"dispatch_journal_write_failed", "billable_decision_unfinished"} <= {
            row["reason"] for row in report["findings"]
        }
        assert client.before == []
    else:
        assert len(client.before) == 1
        assert [(row["decision"], row["reason"]) for row in model_rows] == [
            ("allow", "within_policy"), ("review_required", "cost_incomplete"),
        ]
        assert cli.usage_report(root)["dispatch_cost"]["unknown_calls"] == 1
    assert cli.usage_report(root)["dispatch_cost"]["known_usd"] is None
    assert state(root)["tasks"]["one"]["status"] == "failed"
    before = records(root)
    calls_before = len(client.before)
    monkeypatch.delenv("VANGUARD_CONTROL_PLANE")
    assert cli.main(["resume", str(root)]) == 1
    assert records(root) == before
    assert len(client.before) == calls_before
    assert_redacted(root)


@pytest.mark.parametrize("tampering", ["route", "scope", "partial_json"])
def test_tampered_evidence_is_blocked_before_retry(launch, monkeypatch, capsys, tampering):
    run, root, plan = launch
    plan["control_plane"] = {"max_retries": 1}
    client = Client(root, [(call("write_file", path="elsewhere.txt", content=MARKER), priced(0))])
    assert run(client) == 1
    assert len(client.before) == 1
    assert_redacted(root)
    if tampering == "route":
        path = root / "runtime.json"
        runtime = json.loads(path.read_text(encoding="utf-8"))
        runtime["routes"]["implementer"]["model"] = MARKER
        path.write_text(json.dumps(runtime), encoding="utf-8")
    else:
        path = root / "dispatch.jsonl"
        if tampering == "scope":
            rows = records(root)
            rows[0]["scope"]["envelope_sha256"] = "0" * 64
            path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        else:
            with path.open("a", encoding="utf-8") as journal:
                journal.write(f'{{"{MARKER}"')

    altered = path.read_bytes()
    report = reconcile(root)
    assert report["decision"] == "blocked"
    assert report["findings"][0]["status"] == ("corruption" if tampering == "partial_json" else "mismatch")
    assert MARKER not in json.dumps(report)
    assert path.read_bytes() == altered
    monkeypatch.delenv("VANGUARD_CONTROL_PLANE")
    capsys.readouterr()
    assert cli.main(["resume", str(root), "--retry-failed"]) == 1
    diagnostic = {
        "route": "Control plane envelope does not match",
        "scope": "Dispatch identity does not match",
        "partial_json": "Dispatch journal cannot be read",
    }
    assert diagnostic[tampering] in capsys.readouterr().err
    assert len(client.before) == 1
    assert path.read_bytes() == altered


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("retry", [False, True])
def test_coordination_and_local_route_survive_resume(tmp_path, monkeypatch, enabled, retry):
    repo = make_project(tmp_path)
    root = tmp_path / "run"
    plan = contract([task("one")])
    plan["control_plane"] = {"max_retries": 1}
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan), encoding="utf-8")
    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", str(int(enabled)))
    write = (call("write_file", path="one.txt", content="ok"), priced(0))
    clients = [Client(root, [write, OSError(MARKER)]),
               Client(root, [*([write] if retry else []), ({"content": MARKER}, priced(0))])]
    observed = []

    def stub_worker(route, *args):
        coordination = json.loads((root / "coordination.json").read_text(encoding="utf-8"))
        observed.append((route["backend"], route["model"], coordination["status"],
                         coordination["run_id"], coordination["paths"]))
        return LocalWorker(clients[len(observed) - 1])

    monkeypatch.setattr(cli, "worker_for", stub_worker)
    assert cli.main(["run", str(path), "--repo", str(repo), "--run-dir", str(root),
                     "--profile", "lmstudio", "--model", "fixture-route"]) == 75
    prior = records(root)
    original = state(root)
    monkeypatch.delenv("VANGUARD_CONTROL_PLANE")
    assert cli.main(["resume", str(root), *(["--retry-failed"] if retry else [])]) == 0
    assert observed == [("local", "fixture-route", "active", original["run_id"], ["one.txt"])] * 2
    assert [len(client.before) for client in clients] == [2, 2 if retry else 1]
    assert state(root)["tasks"]["one"]["attempt"] == (2 if retry else 1)
    assert json.loads((root / "coordination.json").read_text(encoding="utf-8"))["status"] == "released"
    if enabled:
        current = records(root)
        assert current[:len(prior)] == prior
        assert current[len(prior):]
        assert {row["attempt"] for row in current[len(prior):]} == {2 if retry else 1}
    else:
        assert all(not (root / name).exists() for name in P1_ARTIFACTS)
    assert_redacted(root, enabled=enabled)


def test_opaque_subprocess_reports_unknown_spend(tmp_path, monkeypatch):
    repo = make_project(tmp_path)
    root = tmp_path / "run"
    path = tmp_path / "plan.json"
    plan = contract([task("one")])
    plan["tasks"][0]["prompt"] += " " + MARKER
    path.write_text(json.dumps(plan), encoding="utf-8")
    monkeypatch.setenv("VANGUARD_CONTROL_PLANE", "1")
    monkeypatch.setattr(cli, "authorize_codex", lambda *args: None)
    calls = []

    def stub_process(argv, directory, timeout, *, env, input_text, cancel=None, **kwargs):
        assert cancel is None or callable(cancel)
        calls.append(argv)
        assert MARKER in input_text
        (directory / "one.txt").write_text("ok", encoding="utf-8")
        output = json.dumps({"type": "turn.completed", "usage": {
            "input_tokens": 4, "output_tokens": 2, "cost_usd": 0.25,
        }, "marker": MARKER})
        return {"code": 0, "output": output, "seconds": 0}

    monkeypatch.setattr(cli, "authorize_codex", lambda selected, root, account_status: None)
    monkeypatch.setattr("vanguard.agents.run", stub_process)
    assert cli.main(["run", str(path), "--repo", str(repo), "--run-dir", str(root),
                     "--profile", "codex"]) == 0
    invocation, = calls
    assert invocation[1] == "exec"
    decision, result = records(root)
    assert (decision["operation"], decision["decision"], decision["billable"]) == ("worker", "allow", True)
    assert decision["correlation_id"] == result["correlation_id"]
    assert (result["outcome"], result["usage"], result["cost_usd"]) == ("returned", {}, None)
    assert result["usage_complete"] is False
    assert result["price_reported"] is False
    assert cli.usage_report(root)["dispatch_cost"] == {
        "known_usd": None, "known_calls": 0, "unknown_calls": 1,
        "complete": False, "journal_write_failed": False,
    }
    assert_redacted(root)
