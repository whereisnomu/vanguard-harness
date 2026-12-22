import hashlib
import json
import subprocess

from vanguard.project_view import register_project_run


def git(path, *args):
    return subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@localhost", *args],
                          cwd=path, check=True, capture_output=True, text=True).stdout.strip()


def setup_project(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "commit", "--allow-empty", "-m", "base")
    return repo


def make_source(repo, tmp_path, run_id, name, check):
    base = git(repo, "rev-parse", "HEAD")
    tree = tmp_path / ("tree-" + name)
    git(repo, "worktree", "add", "--detach", str(tree), base)
    (tree / (name + ".txt")).write_text("ok", encoding="utf-8")
    git(tree, "add", name + ".txt")
    git(tree, "commit", "-m", name)
    head = git(tree, "rev-parse", "HEAD")
    plan = {"version": 1, "name": name, "spec": "Create a file",
            "tasks": [{"id": name, "title": name, "prompt": "Create a file",
                       "paths": [name + ".txt"], "depends_on": [], "checks": [check]}],
            "integration_checks": [["{python}", "-c", "pass"]]}
    run = tmp_path / ("run-" + name)
    run.mkdir()
    state = {"run_id": run_id, "repo": str(repo), "base": base, "status": "complete",
             "integration_head": head, "plan_hash": hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest(),
             "check_policy": {"backend": "native", "image": None, "inherit_env": False},
             "quality_sha256": hashlib.sha256(b"{}").hexdigest(),
             "tasks": {name: {"status": "merged"}}}
    (run / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    (run / "state.json").write_text(json.dumps(state), encoding="utf-8")
    register_project_run(repo, run_id, run)


def test_combines_two_verified_runs_without_modifying_user_checkout(tmp_path):
    from vanguard.project_integration import integrate_runs

    repo = setup_project(tmp_path)
    check = ["{python}", "-c", "pass"]
    make_source(repo, tmp_path, "111111111111", "one", check)
    make_source(repo, tmp_path, "222222222222", "two", check)
    base = git(repo, "rev-parse", "HEAD")
    result = integrate_runs(repo, ["111111111111", "222222222222"])
    assert result["status"] == "verified"
    from pathlib import Path
    assert (Path(result["worktree"]) / "one.txt").read_text() == "ok"
    assert (Path(result["worktree"]) / "two.txt").read_text() == "ok"
    assert git(repo, "rev-parse", "HEAD") == base
    assert git(repo, "status", "--porcelain") == ""


def test_disjoint_semantic_conflict_fails_combined_checks(tmp_path):
    from vanguard.project_integration import integrate_runs

    repo = setup_project(tmp_path)
    check = ["{python}", "-c", "from pathlib import Path; assert not Path('two.txt').exists()"]
    make_source(repo, tmp_path, "111111111111", "one", check)
    make_source(repo, tmp_path, "222222222222", "two", ["{python}", "-c", "pass"])
    result = integrate_runs(repo, ["111111111111", "222222222222"])
    assert result["status"] == "blocked"
    assert result["blocker_code"] == "acceptance_failed"
    assert git(repo, "status", "--porcelain") == ""
