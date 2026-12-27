"""Public runner behavior using real disposable Git repositories and fixture workers."""
import json
import os
import threading
import time
from pathlib import Path

import pytest

from vanguard.process import git
from vanguard.memory import Memory
from vanguard.coordination import ProjectCoordinator
from vanguard.runner import Orchestrator


@pytest.fixture
def repo(tmp_path):
    p = tmp_path / "user-repo"
    p.mkdir()
    git(p, "init", "-b", "main")
    (p / "README.md").write_text("User's original project\n", encoding="utf-8")
    git(p, "add", ".")
    git(p, "-c", "user.name=Test", "-c", "user.email=test@localhost", "commit", "-m", "initial")
    return p


def task(tid, deps=(), paths=None, checks=None):
    return {"id": tid, "title": tid, "prompt": f"Create {tid}.txt", "depends_on": list(deps),
            "paths": paths or [f"{tid}.txt"],
            "checks": checks or [["{python}", "-c", f"from pathlib import Path; assert Path('{tid}.txt').read_text()=='ok'"]]}


def contract(tasks):
    return {"version": 1, "name": "Fixture", "spec": "Combine independently verified changes.",
            "tasks": tasks, "integration_checks": [["{python}", "-c", "print('integration ok')"]]}


def worker(t, directory, context):
    if t.get("depends_on"):
        assert (directory / (t["depends_on"][0] + ".txt")).exists()
    (directory / f"{t['id']}.txt").write_text("ok", encoding="utf-8")
    return {"summary": "fixture worker; no LLM"}


def test_dependency_receives_merged_result_and_user_tree_stays_clean(repo, tmp_path):
    head = git(repo, "rev-parse", "HEAD")
    o = Orchestrator(repo, contract([task("one"), task("two", ["one"])]),
                     tmp_path / "run", worker=worker, max_workers=2)
    result = o.execute()
    assert result["status"] == "complete"
    assert Path(result["learning_report"]).is_file()
    assert result["tasks"]["two"]["status"] == "merged"
    assert (Path(result["integration_path"]) / "two.txt").read_text() == "ok"
    assert git(repo, "rev-parse", "HEAD") == head
    assert git(repo, "status", "--porcelain") == ""
    assert not (repo / "one.txt").exists()


def test_run_persists_control_plane_envelope_without_raw_model_content(repo, tmp_path):
    run = tmp_path / "run"
    result = Orchestrator(repo, contract([task("one")]), run, worker=worker).execute()
    envelope = json.loads((run / "run-envelope.json").read_text(encoding="utf-8"))
    records = (run / "control-plane.jsonl").read_text(encoding="utf-8").splitlines()
    assert result["status"] == "complete"
    assert envelope["run_id"] == result["run_id"]
    assert envelope["task_id"] == "run"
    assert envelope["budgets"]["cost_status"] == "unknown"
    assert len(records) == 1
    assert "prompt" not in envelope
    assert json.loads((run / "state.json").read_text(encoding="utf-8"))["control_plane"] == {
        "version": 1, "envelope": "run-envelope.json", "log": "control-plane.jsonl"
    }
    assert json.loads((run / "coordination.json").read_text(encoding="utf-8"))["status"] == "released"
    assert ProjectCoordinator(tmp_path.parent, repo).active_claims() == []


def test_runner_releases_project_lease_when_worker_is_interrupted(repo, tmp_path):
    def interrupted(t, directory, context):
        raise KeyboardInterrupt("simulated stop")

    with pytest.raises(KeyboardInterrupt):
        Orchestrator(repo, contract([task("one")]), tmp_path / "run", worker=interrupted).execute()
    assert ProjectCoordinator(tmp_path.parent, repo).active_claims() == []


def test_runner_rechecks_head_after_waiting_for_a_project_lease(repo, tmp_path):
    base = git(repo, "rev-parse", "HEAD")
    orchestrator = Orchestrator(repo, contract([task("one")]), tmp_path / "run", worker=worker,
                                runtime={"base_head": base})
    original_acquire = orchestrator.coordination.acquire

    def acquire_then_commit(*args, **kwargs):
        (repo / "README.md").write_text("changed by another chat\n", encoding="utf-8")
        git(repo, "add", "README.md")
        git(repo, "-c", "user.name=Other", "-c", "user.email=other@localhost", "commit", "-m", "other chat")
        return original_acquire(*args, **kwargs)

    orchestrator.coordination.acquire = acquire_then_commit
    with pytest.raises(ValueError, match="while waiting"):
        orchestrator.execute()
    assert orchestrator.coordination.active_claims() == []


def test_resume_rejects_a_valid_but_tampered_control_plane_envelope(repo, tmp_path):
    run = tmp_path / "run"
    plan = contract([task("one")])
    Orchestrator(repo, plan, run, worker=worker).execute()
    value = json.loads((run / "run-envelope.json").read_text(encoding="utf-8"))
    value["allowed_paths"] = ["unrelated.txt"]
    (run / "run-envelope.json").write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(ValueError, match="control-plane envelope"):
        Orchestrator(repo, plan, run, worker=worker, resume=True).execute()


def test_goal_is_persisted_and_reaches_each_worker(repo, tmp_path):
    p = contract([task("one")])
    p["goal"] = {"objective": "Finish the fixture task", "success_criteria": ["one.txt is valid"],
                  "status": "active", "next_action": "one", "source": "user-request"}
    seen = {}

    def recording_worker(t, directory, context):
        seen.update(context["goal"])
        return worker(t, directory, context)

    run = tmp_path / "run"
    result = Orchestrator(repo, p, run, worker=recording_worker).execute()

    assert result["status"] == "complete"
    assert seen["objective"] == "Finish the fixture task"
    assert result["goal"]["status"] == "completed"
    assert result["goal"]["next_action"] == "review-run"
    assert result["goal"]["history"][-1]["event"] == "run_finished"
    goal_text = (run / "GOAL.md").read_text(encoding="utf-8")
    assert "Finish the fixture task" in goal_text
    assert "Status: completed" in goal_text


def test_controller_updates_the_original_project_goal(repo, tmp_path):
    from vanguard.goals import GoalStore

    store = GoalStore(tmp_path / "goals")
    goal = store.create(repo, "Finish the fixture task")
    plan = contract([task("one")])
    plan["goal"] = {"objective": "planner", "success_criteria": ["one.txt is valid"],
                    "status": "active", "next_action": "one", "source": "planner"}
    plan = store.bind_plan(goal["id"], repo, plan)
    result = Orchestrator(repo, plan, tmp_path / "run", worker=worker, goal_store=store).execute()
    saved = store.get(goal["id"], repo)
    assert result["status"] == "complete"
    assert saved["status"] == "completed"
    assert saved["run_id"] == result["run_id"]
    assert saved["history"][-1]["event"] == "run_update"


def test_c03_goal_update_on_task_failure(repo, tmp_path):
    def broken(t, directory, context):
        raise RuntimeError("C03 fixture failure")

    run = tmp_path / "run"
    result = Orchestrator(repo, contract([task("one")]), run, worker=broken).execute()
    events = [json.loads(line) for line in (run / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    failure_events = [
        {key: value for key, value in entry.items() if key != "at"}
        for entry in events if entry["event"] in {"goal_updated", "task_failed", "run_finished"}
    ]
    assert failure_events == [
        {"event": "goal_updated", "reason": "task_failed", "status": "active",
         "next_action": "inspect:one", "revision": 1},
        {"event": "task_failed", "task": "one", "error": "C03 fixture failure"},
        {"event": "goal_updated", "reason": "run_finished", "status": "failed",
         "next_action": "inspect-run", "revision": 2},
        {"event": "run_finished", "status": "failed"},
    ]
    assert result["tasks"]["one"]["status"] == "failed"
    assert result["status"] == "failed"
    goal = result["goal"]
    assert (goal["status"], goal["next_action"], goal["revision"]) == ("failed", "inspect-run", 2)
    assert [{key: value for key, value in entry.items() if key != "at"} for entry in goal["history"]] == [
        {"event": "run_started", "status": "active", "next_action": "one", "revision": 0},
        {"event": "task_failed", "status": "active", "next_action": "inspect:one", "revision": 1},
        {"event": "run_finished", "status": "failed", "next_action": "inspect-run", "revision": 2},
    ]


def test_reviewed_memory_is_only_injected_into_matching_project_task(repo, tmp_path):
    harness_state = tmp_path / ".vanguard"
    memory = Memory(harness_state / "memory.sqlite3")
    memory.put("lesson:one", str(repo), "Previous runs: reviewed lesson for task one",
               "learning/proposal.json", kind="approved-learning")
    seen = {}

    def recording_worker(t, directory, context):
        seen[t["id"]] = context["memory"]
        return worker(t, directory, context)

    runs = harness_state / "runs"
    one = Orchestrator(repo, contract([task("one")]), runs / "one", worker=recording_worker).execute()
    two = Orchestrator(repo, contract([task("two")]), runs / "two", worker=recording_worker).execute()

    assert one["status"] == two["status"] == "complete"
    assert seen["one"] and seen["one"][0]["kind"] == "approved-learning"
    assert seen["two"] == []


def test_failed_task_blocks_dependents(repo, tmp_path):
    def broken(t, directory, context):
        raise RuntimeError("fixture failure")
    o = Orchestrator(repo, contract([task("one"), task("two", ["one"])]), tmp_path / "run", worker=broken)
    r = o.execute()
    assert r["status"] == "failed"
    assert r["goal"]["status"] == "failed"
    assert r["goal"]["next_action"] == "inspect-run"
    assert r["tasks"]["one"]["status"] == "failed"
    assert r["tasks"]["two"]["status"] == "blocked"


def test_green_exit_without_passing_checks_is_failure(repo, tmp_path):
    def liar(t, directory, context):
        return {"summary": "done!"}
    o = Orchestrator(repo, contract([task("one")]), tmp_path / "run", worker=liar)
    assert o.execute()["status"] == "failed"


def test_noop_worker_cannot_be_merged_when_acceptance_check_passes(repo, tmp_path):
    base = git(repo, "rev-parse", "HEAD")
    run = tmp_path / "run"

    def no_op(t, directory, context):
        return {"summary": "no changes required"}

    no_op_task = task("one", checks=[["{python}", "-c", "print('acceptance passes without changes')"]])

    result = Orchestrator(repo, contract([no_op_task]), run, worker=no_op).execute()

    assert result["status"] == "failed"
    assert result["tasks"]["one"]["status"] == "failed"
    assert "no changes" in result["tasks"]["one"]["error"].lower()

    integration = Path(result["integration_path"])
    assert git(integration, "rev-parse", "HEAD") == base
    assert git(integration, "status", "--porcelain") == ""

    evidence = json.loads((run / "evidence" / "one-1.json").read_text(encoding="utf-8"))
    assert evidence["base"] == evidence["commit"] == base
    assert evidence["git_after_commit"]["head"] == base
    base_tree = git(repo, "rev-parse", f"{base}^{{tree}}")
    assert evidence["worker_delta"] == {
        "base_tree": base_tree,
        "task_tree": base_tree,
        "has_changes": False,
    }


def test_out_of_scope_changes_are_rejected(repo, tmp_path):
    def rogue(t, directory, context):
        worker(t, directory, context)
        (directory / "README.md").write_text("clobber", encoding="utf-8")
        return {}
    o = Orchestrator(repo, contract([task("one")]), tmp_path / "run", worker=rogue)
    r = o.execute()
    assert r["status"] == "failed"
    assert "scope" in r["tasks"]["one"]["error"].lower()
    assert (repo / "README.md").read_text().startswith("User's")


def test_dirty_user_repo_is_rejected_before_worktrees(repo, tmp_path):
    (repo / "README.md").write_text("Uncommitted user work", encoding="utf-8")
    with pytest.raises(ValueError, match="clean"):
        Orchestrator(repo, contract([task("one")]), tmp_path / "run", worker=worker).execute()
    assert (repo / "README.md").read_text() == "Uncommitted user work"


def test_red_gate_requires_expected_failure_and_green_after_worker(repo, tmp_path):
    t = task("one")
    t["red"] = {"check": 0, "contains": "FileNotFoundError"}
    o = Orchestrator(repo, contract([t]), tmp_path / "run", worker=worker)
    r = o.execute()
    assert r["status"] == "complete"
    assert r["tasks"]["one"]["red"]["code"] != 0
    assert r["tasks"]["one"]["checks"][0]["code"] == 0


def test_bad_integration_gate_prevents_complete(repo, tmp_path):
    p = contract([task("one")])
    p["integration_checks"] = [["{python}", "-c", "raise SystemExit(9)"]]
    r = Orchestrator(repo, p, tmp_path / "run", worker=worker).execute()
    assert r["status"] == "failed"
    assert r["integration_checks"][0]["code"] == 9


def test_resume_does_not_repeat_merged_worker(repo, tmp_path):
    calls = []
    def counted(t, directory, context):
        calls.append(t["id"])
        return worker(t, directory, context)
    run = tmp_path / "run"
    p = contract([task("one")])
    Orchestrator(repo, p, run, worker=counted).execute()
    assert Orchestrator(repo, p, run, worker=counted, resume=True).execute()["status"] == "complete"
    assert calls == ["one"]
    assert json.loads((run / "state.json").read_text())["status"] == "complete"


def test_worker_committing_out_of_scope_still_gets_rejected(repo, tmp_path):
    def rogue_commit(t, directory, context):
        worker(t, directory, context)
        (directory / "README.md").write_text("Unauthorized edit", encoding="utf-8")
        git(directory, "add", "-A")
        git(directory, "-c", "user.name=Test", "-c", "user.email=test@localhost", "commit", "-m", "oops")
        return {}
    r = Orchestrator(repo, contract([task("one")]), tmp_path / "run", worker=rogue_commit).execute()
    assert r["status"] == "failed"
    assert "scope" in r["tasks"]["one"]["error"].lower()


def test_transitive_failed_dependencies_never_remain_pending(repo, tmp_path):
    def broken(t, directory, context):
        raise RuntimeError("failed upstream")
    tasks = [task("three", ["two"]), task("two", ["one"]), task("one")]
    r = Orchestrator(repo, contract(tasks), tmp_path / "run", worker=broken).execute()
    assert r["tasks"]["three"]["status"] == "blocked"


def test_check_that_changes_staged_merge_content_is_rejected(repo, tmp_path):
    # A check must observe behavior; it cannot quietly change the merge being verified.
    t = task("one")
    p = contract([t])
    p["integration_checks"] = [["{python}", "-c",
                                "from pathlib import Path; Path('one.txt').write_text('tampered')"]]
    r = Orchestrator(repo, p, tmp_path / "run", worker=worker).execute()
    assert r["status"] == "failed"


def test_independent_tasks_really_run_concurrently(repo, tmp_path):
    barrier = threading.Barrier(2)
    def parallel(t, directory, context):
        barrier.wait(timeout=5)
        return worker(t, directory, context)
    r = Orchestrator(repo, contract([task("one"), task("two")]), tmp_path / "run",
                     worker=parallel, max_workers=2).execute()
    assert r["status"] == "complete"
    assert all(v["status"] == "merged" for v in r["tasks"].values())


def test_overlapping_scopes_are_serialized_without_declared_dependencies(repo, tmp_path):
    lock = threading.Lock()
    counter = {"active": 0, "peak": 0}
    def append(t, directory, context):
        with lock:
            counter["active"] += 1
            counter["peak"] = max(counter["peak"], counter["active"])
        time.sleep(0.05)
        path = directory / "shared.txt"
        text = path.read_text() if path.exists() else ""
        path.write_text(text + t["id"] + "\n", encoding="utf-8")
        with lock:
            counter["active"] -= 1
        return {}
    tasks = [task(tid, paths=["shared.txt"], checks=[["{python}", "-c",
              f"from pathlib import Path; assert '{tid}' in Path('shared.txt').read_text()"]])
             for tid in ("one", "two")]
    r = Orchestrator(repo, contract(tasks), tmp_path / "run", worker=append, max_workers=2).execute()
    assert r["status"] == "complete"
    assert counter["peak"] == 1
    assert (Path(r["integration_path"]) / "shared.txt").read_text().splitlines() == ["one", "two"]


def test_merge_check_cannot_silently_stage_an_unrequested_edit(repo, tmp_path):
    code = ("from pathlib import Path; import subprocess; "
            "p=Path.cwd(); "
            "exec(\"if p.name == 'integration':\\n "
            "Path('README.md').write_text('unrequested')\\n "
            "subprocess.run(['git','add','README.md'],check=True)\"); "
            "assert Path('one.txt').read_text() == 'ok'")
    t = task("one", checks=[["{python}", "-c", code]])
    r = Orchestrator(repo, contract([t]), tmp_path / "run", worker=worker).execute()
    assert r["status"] == "failed"
    assert "staged" in r["tasks"]["one"]["error"]
    assert (Path(r["integration_path"]) / "README.md").read_text().startswith("User's")


def test_successful_retry_replaces_current_error_and_keeps_history(repo, tmp_path):
    def broken(t, directory, context):
        raise RuntimeError("first attempt failed")
    p = contract([task("one")])
    run_dir = tmp_path / "run"
    Orchestrator(repo, p, run_dir, worker=broken).execute()
    result = Orchestrator(repo, p, run_dir, worker=worker, resume=True, retry_failed=True).execute()
    assert result["status"] == "complete"
    assert "error" not in result["tasks"]["one"]
    assert "first attempt failed" in (run_dir / "events.jsonl").read_text()


def test_external_edit_in_owned_path_blocks_integration(repo, tmp_path):
    def edit_from_another_client(t, directory, context):
        result = worker(t, directory, context)
        (repo / "one.txt").write_text("external edit", encoding="utf-8")
        return result

    run = tmp_path / "run"
    result = Orchestrator(repo, contract([task("one")]), run, worker=edit_from_another_client).execute()
    assert result["status"] == "failed"
    assert result["tasks"]["one"]["blocker_code"] == "external_edit"
    assert (repo / "one.txt").read_text(encoding="utf-8") == "external edit"
    assert '"event": "integration_blocked"' in (run / "events.jsonl").read_text(encoding="utf-8")


def test_changed_base_blocks_integration(repo, tmp_path):
    def commit_from_another_client(t, directory, context):
        result = worker(t, directory, context)
        (repo / "README.md").write_text("new base", encoding="utf-8")
        git(repo, "add", "README.md")
        git(repo, "-c", "user.name=Other", "-c", "user.email=other@localhost", "commit", "-m", "other")
        return result

    result = Orchestrator(repo, contract([task("one")]), tmp_path / "run",
                          worker=commit_from_another_client).execute()
    assert result["status"] == "failed"
    assert result["tasks"]["one"]["blocker_code"] == "stale_base"

@pytest.mark.parametrize(("backend", "tools", "unavailable", "message"), [
    ("local", ["nonexistent"], [], "unknown specialized tool nonexistent"),
    ("hermes", ["cli_anything_catalog"], [], "cli_anything_catalog is unsupported on hermes"),
    ("local", ["cli_anything_catalog"], [], "requires selected skills: cli-anything"),
    ("local", [], ["skill:missing"], "mandatory capabilities unavailable on local: skill:missing"),
])
def test_invalid_classified_route_stops_before_worktree_or_dispatch(
        repo, tmp_path, backend, tools, unavailable, message):
    classified = task("one")
    classified["classification"] = {"intent": "implement", "domain": "backend",
                                    "rationale": "Given requirement", "confidence": 1,
                                    "tools": tools, "unavailable": unavailable}
    before = git(repo, "worktree", "list", "--porcelain")
    dispatched = []

    def observe_worker(*args):
        dispatched.append(True)
        return worker(*args)

    with pytest.raises(ValueError, match=f"one: .*{message}"):
        Orchestrator(repo, contract([classified]), tmp_path / "run", observe_worker,
                     worker_routes={"implementer": {"backend": backend}}).execute()
    assert not dispatched
    assert git(repo, "worktree", "list", "--porcelain") == before


def test_integration_works_without_global_git_identity(tmp_path, monkeypatch):
    empty = tmp_path / "empty-git-config"
    empty.touch()
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    # Append a config entry so restoring the fixture never overwrites an
    # inherited empty Git value, which Windows may remove from the environment.
    index = int(os.environ.get("GIT_CONFIG_COUNT", "0"))
    while f"GIT_CONFIG_KEY_{index}" in os.environ or f"GIT_CONFIG_VALUE_{index}" in os.environ:
        index += 1
    monkeypatch.setenv(f"GIT_CONFIG_KEY_{index}", "user.useConfigOnly")
    monkeypatch.setenv(f"GIT_CONFIG_VALUE_{index}", "true")
    monkeypatch.setenv("GIT_CONFIG_COUNT", str(index + 1))
    for name in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME",
                 "GIT_COMMITTER_EMAIL", "EMAIL"):
        monkeypatch.delenv(name, raising=False)
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    (repo / "README.md").write_text("baseline\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@localhost", "commit", "-m", "initial")
    result = Orchestrator(repo, contract([task("one")]), tmp_path / "run", worker=worker).execute()
    assert result["status"] == "complete", result["tasks"]
