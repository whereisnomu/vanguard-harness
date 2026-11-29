import json
from pathlib import Path
from shutil import copy2

import pytest

from test_continuation import make_project
from test_runner import contract, task, worker
from vanguard import cli
from vanguard.process import git
from vanguard.reconciliation import reconcile
from vanguard.runner import Orchestrator


@pytest.fixture
def saved_run(tmp_path, monkeypatch):
    def create(enabled=False, **options):
        monkeypatch.setenv("VANGUARD_CONTROL_PLANE", str(int(enabled)))
        repo = make_project(tmp_path)
        root = tmp_path / "run"
        plan = contract([task("one")])
        plan["control_plane"] = options
        Orchestrator(repo, plan, root, worker=worker, runtime={}).execute()
        return root
    return create


def invoke(root, capsys):
    try:
        code = cli.main(["reconcile", str(root)])
    except SystemExit as error:
        code = error.code
    captured = capsys.readouterr()
    return code, captured.out or captured.err


def test_p0_only_cli_and_api_agree(saved_run, capsys):
    root = saved_run()
    code, output = invoke(root, capsys)
    assert code == 0, output
    report = json.loads(output)
    assert report == reconcile(root)
    assert report["decision"] == "safe_to_continue"
    assert report["findings"] == []
    state = json.loads((root / "state.json").read_text(encoding="utf-8"))
    assert report["run_id"] == state["run_id"]
    assert report["rollback_target"] == state["base"]
    assert report["observed_head"] == report["expected_head"] == state["integration_head"]


@pytest.mark.parametrize("case,status,reason,decision,exit_code", [
    ("clean", None, None, "safe_to_continue", 0),
    ("missing", "missing", "artifact_missing", "human_review", 1),
    ("pending", "unknown", "billable_decision_unfinished", "human_review", 1),
    ("empty", "missing", "merged_worker_evidence_missing", "human_review", 1),
    ("partial", "corruption", "journal_truncated", "blocked", 2),
    ("invalid", "corruption", "artifact_invalid", "blocked", 2),
    ("invalid_result", "corruption", "artifact_invalid", "blocked", 2),
    ("scope", "mismatch", "task_envelope_mismatch", "blocked", 2),
    ("nonfinite_envelope", "corruption", "artifact_invalid", "blocked", 2),
    ("dispatch_scope", "mismatch", "dispatch_identity_mismatch", "blocked", 2),
    ("routes", "mismatch", "route_mismatch", "blocked", 2),
    ("retry_unknown", "unknown", "retry_budget_unknown", "human_review", 1),
    ("retry_exhausted", "mismatch", "retry_budget_exhausted", "blocked", 2),
    ("head_and_missing", "mismatch", "integration_head_drift", "blocked", 2),
])
def test_p1_decisions(saved_run, capsys, case, status, reason, decision, exit_code):
    options = {"max_retries": 0} if case == "retry_exhausted" else {}
    root = saved_run(enabled=True, **options)
    journal = root / "dispatch.jsonl"
    state_path = root / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    if case in ("missing", "head_and_missing"):
        journal.unlink()
    if case == "head_and_missing":
        state["integration_head"] = state["base"]
    if case == "pending":
        journal.write_bytes(journal.read_bytes().splitlines(keepends=True)[0])
    if case == "empty":
        journal.write_bytes(b"")
    if case == "partial":
        journal.write_bytes(journal.read_bytes()[:-3])
    if case == "invalid":
        journal.write_bytes(b"bad json\n")
    if case == "invalid_result":
        rows = [json.loads(line) for line in journal.read_bytes().splitlines()]
        rows[-1]["outcome"] = "unrecognized"
        journal.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    if case == "dispatch_scope":
        rows = [json.loads(line) for line in journal.read_bytes().splitlines()]
        rows[0]["scope"]["envelope_sha256"] = "0" * 64
        journal.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    if case in ("scope", "nonfinite_envelope"):
        path = root / "envelope.json"
        envelope = json.loads(path.read_text(encoding="utf-8"))
        if case == "scope":
            envelope["tasks"]["one"]["allowed_paths"] = ["other.txt"]
        else:
            envelope["tasks"]["one"]["budgets"]["max_cost"] = float("inf")
        path.write_text(json.dumps(envelope), encoding="utf-8")
    if case == "routes":
        state["envelope_routes_sha256"] = "0" * 64
    if case.startswith("retry_"):
        state["tasks"]["one"]["status"] = "failed"
        state["status"] = "failed"
    state_path.write_text(json.dumps(state), encoding="utf-8")
    code, output = invoke(root, capsys)
    assert code == exit_code, output
    report = json.loads(output)
    assert report["decision"] == decision
    if reason:
        assert (status, reason) in {(f["status"], f["reason"]) for f in report["findings"]}
    else:
        assert report["findings"] == []
    if case == "head_and_missing":
        assert any(f["status"] == "missing" for f in report["findings"])
        assert report["observed_head"] != report["expected_head"]


def test_reconciliation_preserves_artifacts_and_git(saved_run, capsys, monkeypatch):
    root = saved_run(enabled=True)
    state = json.loads((root / "state.json").read_text(encoding="utf-8"))
    integration, repo = Path(state["integration_path"]), Path(state["repo"])

    def reject_execution(*args, **kwargs):
        pytest.fail("reconciliation attempted execution")

    monkeypatch.setattr(cli, "worker_for", reject_execution)
    monkeypatch.setattr(Orchestrator, "execute", reject_execution)
    monkeypatch.setattr(Orchestrator, "abort_merge", reject_execution)

    def snapshot():
        files = {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}
        refs = git(repo, "for-each-ref", "--format=%(refname) %(objectname)")
        trees = []
        for tree in (repo, integration):
            index = Path(git(tree, "rev-parse", "--git-path", "index"))
            trees.append((git(tree, "rev-parse", "HEAD"), (tree / index).read_bytes(),
                          git(tree, "--no-optional-locks", "status", "--porcelain=v2"),
                          {p: p.read_bytes() for p in tree.iterdir() if p.is_file() and p.name != ".git"}))
        return files, refs, trees

    before = snapshot()
    code, output = invoke(root, capsys)
    assert code == 0, output
    assert snapshot() == before


def test_restore_drill_checks_artifact_copy(saved_run, tmp_path, capsys, monkeypatch):
    root = saved_run(enabled=True)
    monkeypatch.delenv("VANGUARD_CONTROL_PLANE")
    copy = tmp_path / "restore"
    copy.mkdir()
    for artifact in root.iterdir():
        if artifact.is_file():
            copy2(artifact, copy)

    code, output = invoke(copy, capsys)
    assert code == 0, output
    assert json.loads(output) == reconcile(copy) == reconcile(root)
    (copy / "control-plane.jsonl").unlink()
    code, output = invoke(copy, capsys)
    assert code == 1, output
    assert json.loads(output)["findings"] == [{
        "source": "control-plane.jsonl", "status": "missing",
        "reason": "artifact_missing", "decision": "human_review",
    }]
    copy2(root / "control-plane.jsonl", copy)
    assert reconcile(copy)["decision"] == "safe_to_continue"
