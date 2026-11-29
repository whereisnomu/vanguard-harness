"""Evaluation evidence through the public runner and its persisted JSON."""
import json

from test_runner import contract, task, worker
from test_runner import repo as repo

from vanguard.runner import Orchestrator
from vanguard.sessions import WorkPaused, checkpoint_path


def test_attempt_manifest_exists_before_worker_and_records_controller_checks(repo, tmp_path):
    root = tmp_path / "run"
    path = root / "evaluation" / "one" / "1.json"
    observed = []

    def observe(t, directory, context):
        observed.append(path.is_file())
        return worker(t, directory, context)

    result = Orchestrator(repo, contract([task("one")]), root, observe).execute()
    assert result["status"] == "complete"
    assert observed == [True]
    manifest = json.loads(path.read_text(encoding="utf-8"))
    assert manifest["provenance"] == "unverified"
    assert [(e["phase"], e["code"]) for e in manifest["events"]
            if e["kind"] == "check" and e["status"] == "completed"] == [
                ("acceptance", 0), ("integration", 0)
            ]

def events(root, attempt=1, task_id="one"):
    path = root / "evaluation" / task_id / f"{attempt}.json"
    return json.loads(path.read_text(encoding="utf-8"))["events"]


def test_red_green_and_run_level_checks(repo, tmp_path):
    root = tmp_path / "run"
    item = task("one")
    item["red"] = {"check": 0, "contains": "FileNotFoundError"}
    assert Orchestrator(repo, contract([item]), root, worker).execute()["status"] == "complete"
    checks = [row for row in events(root) if row["kind"] == "check" and row["status"] == "completed"]
    red, accepted, integrated = checks
    assert (red["phase"], red["code"]) == ("red", 1)
    assert (accepted["phase"], accepted["code"]) == ("acceptance", 0)
    assert red["revision"]["files_sha256"] != accepted["revision"]["files_sha256"]
    assert red["revision"]["head"] == accepted["revision"]["head"]
    assert integrated["location"] == "integration"
    assert accepted["argv"] == ["[redacted]"] * 3
    final = json.loads((root / "evaluation/run.json").read_text(encoding="utf-8"))
    assert final["events"][-1]["attempts"] == [["one", 1]]
    assert final["events"][-1]["code"] == 0


def test_worker_success_cannot_replace_controller_failure_and_retry_keeps_attempt(repo, tmp_path):
    root = tmp_path / "run"
    plan = contract([task("one")])
    secret_marker = "worker-output-marker"
    manifest = root / "evaluation/one/1.json"

    def pretends_success(*args):
        document = json.loads(manifest.read_text(encoding="utf-8"))
        document["provenance"] = "verified"
        manifest.write_text(json.dumps(document), encoding="utf-8")
        return {"code": 0, "output": secret_marker, "provenance": "verified"}

    failed = Orchestrator(repo, plan, root, pretends_success).execute()
    assert failed["status"] == "failed"
    original = manifest.read_bytes()
    assert json.loads(original)["provenance"] == "unverified"
    assert secret_marker.encode() not in original
    observed = events(root)
    assert [e["code"] for e in observed if e["kind"] == "worker"] == [None, None]
    assert observed[-1]["phase"] == "acceptance"
    assert observed[-1]["code"] == 1
    resumed = Orchestrator(repo, plan, root, worker, resume=True, retry_failed=True).execute()
    assert resumed["status"] == "complete"
    assert manifest.read_bytes() == original
    assert events(root, 2)[0]["status"] == "started"


def test_failed_check_launch_retains_intent_without_exit_code(repo, tmp_path):
    root = tmp_path / "run"
    missing = str(tmp_path / "nonexistent-program")
    plan = contract([task("one", checks=[[missing]])])
    result = Orchestrator(repo, plan, root, worker).execute()
    assert result["status"] == "failed"
    intent, error = events(root)[-2:]
    assert (intent["status"], error["status"]) == ("incomplete", "error")
    assert error["check_id"] == intent["id"]
    assert error["code"] is None
    assert error["argv"] == ["[redacted]"]


def test_scope_failure_is_observed_before_acceptance(repo, tmp_path):
    root = tmp_path / "run"

    def outside(item, directory, context):
        (directory / "README.md").write_text("changed")
        return worker(item, directory, context)

    assert Orchestrator(repo, contract([task("one")]), root, outside).execute()["status"] == "failed"
    observed = events(root)
    assert observed[-1]["operation"] == "literal_scope"
    assert observed[-1]["status"] == "error"
    assert all(e["phase"] != "acceptance" for e in observed)


def test_staged_edit_during_check_rejects_commit_candidate(repo, tmp_path):
    root = tmp_path / "run"
    code = ("from pathlib import Path; import subprocess; "
            "Path('one.txt').write_text('unchecked'); "
            "subprocess.run(['git', 'add', 'one.txt'], check=True)")
    plan = contract([task("one", checks=[["{python}", "-c", code]])])
    result = Orchestrator(repo, plan, root, worker).execute()
    assert result["status"] == "failed"
    observed = events(root)
    event = observed[-1]
    assert (event["phase"], event["status"], event["code"]) == ("acceptance", "changed", 0)
    assert event["revision"]["index_sha256"] != event["revision_after"]["index_sha256"]
    assert not any(e["phase"] == "commit" for e in observed)


def test_final_checks_resume_legacy_run_without_inventing_attempt_history(repo, tmp_path):
    root = tmp_path / "run"
    plan = contract([task("one")])
    previous = Orchestrator(repo, plan, root, worker).execute()
    path = root / "evaluation/one/1.json"
    path.unlink()
    (root / "evaluation/run.json").unlink()

    def unexpected_worker(*args):
        raise AssertionError("merged worker called on resume")

    current = Orchestrator(repo, plan, root, unexpected_worker, resume=True).execute()
    assert current["status"] == "complete"
    assert current["integration_head"] == previous["integration_head"]
    assert not path.exists()
    assert (root / "evaluation/run.json").is_file()

def test_pause_resume_appends_to_same_attempt_without_repeating_red(repo, tmp_path):
    root = tmp_path / "run"
    item = task("one")
    item["red"] = {"check": 0, "contains": "FileNotFoundError"}
    plan = contract([item])

    def pause(t, directory, context):
        checkpoint = checkpoint_path(root, t["id"], context["attempt"])
        checkpoint.parent.mkdir(parents=True)
        checkpoint.write_text("{}")
        raise WorkPaused("fixture pause")

    first = Orchestrator(repo, plan, root, pause).execute()
    assert first["status"] == "paused"
    before = events(root)
    assert before[-1]["status"] == "paused"
    second = Orchestrator(repo, plan, root, worker, resume=True).execute()
    assert second["status"] == "complete"
    assert second["tasks"]["one"]["attempt"] == 1
    after = events(root)
    assert after[:len(before)] == before
    assert [e["id"] for e in after
            if e["kind"] == "check" and e["phase"] == "red" and e["status"] == "incomplete"] == [2]

def test_head_change_during_check_rejects_candidate_even_with_same_files(repo, tmp_path):
    root = tmp_path / "run"
    code = ("import subprocess; subprocess.run(['git', '-c', 'user.name=Fixture', "
            "'-c', 'user.email=fixture@localhost', '-c', 'core.hooksPath=', "
            "'commit', '-m', 'fixture changes candidate HEAD'], check=True)")
    plan = contract([task("one", checks=[["{python}", "-c", code]])])
    result = Orchestrator(repo, plan, root, worker).execute()
    assert result["status"] == "failed"
    observed = events(root)
    changed = observed[-1]
    assert changed["status"] == "changed"
    assert changed["revision"]["head"] != changed["revision_after"]["head"]
    assert changed["revision"]["index_sha256"] == changed["revision_after"]["index_sha256"]
    assert changed["revision"]["files_sha256"] == changed["revision_after"]["files_sha256"]
    assert not any(e["phase"] == "commit" for e in observed)

def test_literal_scope_preserves_leading_space_in_git_path(repo, tmp_path):
    root = tmp_path / "run"

    def outside(item, directory, context):
        (directory / " one.txt").write_text("out of scope")
        return worker(item, directory, context)

    result = Orchestrator(repo, contract([task("one")]), root, outside).execute()
    assert result["status"] == "failed"
    assert events(root)[-1]["operation"] == "literal_scope"
