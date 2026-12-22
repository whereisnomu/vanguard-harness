"""Explicit, local integration of completed runs into an isolated Git worktree."""

import hashlib
import json
import uuid

from .contracts import owns, validate
from .coordination import FileLock, project_metadata_dir, repo_identity
from .evaluation import revision
from .process import git, run
from .project_view import RUN_ID, _runs
from .redact import redact, secrets_from_environ
from .runner import IntegrationBlocked, assert_project_current
from .storage import read_json, save_json


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _source(repo, run_id, directory):
    state = read_json(directory / "state.json", {})
    plan = read_json(directory / "plan.json", {})
    if (state.get("run_id") != run_id or state.get("status") != "complete"
            or not state.get("repo") or repo_identity(state["repo"]) != repo_identity(repo)):
        raise ValueError(f"{run_id}: a completed run from this project is required")
    if _digest(plan) != state.get("plan_hash"):
        raise ValueError(f"{run_id}: saved plan does not match the run")
    validate(plan)
    if state.get("check_policy") != {"backend": "native", "image": None, "inherit_env": False}:
        raise ValueError(f"{run_id}: this integration supports native isolated checks only")
    if state.get("quality_sha256") != _digest({}):
        raise ValueError(f"{run_id}: custom quality policy requires the original controller")
    if any(state.get("tasks", {}).get(t["id"], {}).get("status") != "merged" for t in plan["tasks"]):
        raise ValueError(f"{run_id}: all tasks must be merged")
    base, head = state.get("base"), state.get("integration_head")
    if not isinstance(base, str) or not isinstance(head, str):
        raise ValueError(f"{run_id}: missing revisions")
    # Resolve exact object IDs before passing them to Git as revisions.
    import re
    if not all(re.fullmatch(r"[a-f0-9]{40,64}", value) for value in (base, head)):
        raise ValueError(f"{run_id}: invalid revisions")
    git(repo, "merge-base", "--is-ancestor", base, head)
    paths = sorted({p for task in plan["tasks"] for p in task["paths"]})
    from .evaluation import git_bytes
    changed = git_bytes(repo, "diff", "--name-only", "--no-renames", "-z", base, head)
    if any(not owns(p.decode("utf-8", errors="surrogateescape"), paths)
           for p in changed.split(b"\0") if p):
        raise ValueError(f"{run_id}: committed changes exceed declared paths")
    return {"id": run_id, "base": base, "head": head, "plan": plan, "paths": paths}


def integrate_runs(repo, run_ids, timeout=120):
    """Combine accepted commits, rechecking all included contracts after every merge."""
    if (not isinstance(run_ids, list) or not 2 <= len(run_ids) <= 8
            or any(not isinstance(i, str) or not RUN_ID.fullmatch(i) for i in run_ids)
            or len(set(run_ids)) != len(run_ids)):
        raise ValueError("Provide 2..8 distinct run IDs")
    if type(timeout) is not int or timeout < 1:
        raise ValueError("timeout must be a positive integer")
    metadata = project_metadata_dir(repo)
    if metadata is None:
        raise ValueError("A Git project is required")
    with FileLock(metadata / "project-integration.lock"):
        known = _runs(repo)
        if any(run_id not in known for run_id in run_ids):
            raise ValueError("Unknown project run")
        sources = [_source(repo, run_id, known[run_id][0]) for run_id in run_ids]
        base = git(repo, "rev-parse", "HEAD")
        if any(source["base"] != base for source in sources):
            raise ValueError("Runs must share the current project base; replan stale runs")
        paths = sorted({p for source in sources for p in source["paths"]})
        assert_project_current(repo, base, paths)
        directory = metadata / "integrations" / uuid.uuid4().hex
        directory.mkdir(parents=True)
        tree = directory / "tree"
        report = {"version": 1, "status": "in_progress", "base": base, "runs": run_ids,
                  "worktree": str(tree), "checks": [], "report": str(directory / "report.json")}
        save_json(directory / "report.json", report)
        try:
            git(repo, "-c", "core.hooksPath=", "worktree", "add", "--detach", str(tree), base)
            included = []
            for source in sources:
                assert_project_current(repo, base, paths)
                try:
                    git(tree, "-c", "user.name=Vanguard", "-c", "user.email=vanguard@localhost",
                        "-c", "core.hooksPath=", "merge", "--no-ff", "--no-edit", source["head"])
                except RuntimeError:
                    if git(tree, "ls-files", "-u"):
                        git(tree, "merge", "--abort")
                        raise IntegrationBlocked("git_conflict", "Git could not combine the runs") from None
                    raise
                included.append(source)
                candidate = revision(tree)
                for item in included:
                    checks = [check for task in item["plan"]["tasks"] for check in task["checks"]]
                    checks += item["plan"]["integration_checks"]
                    for index, argv in enumerate(checks):
                        result = run(argv, tree, timeout, inherit_env=False, log_root=directory,
                                     log_secrets=secrets_from_environ())
                        report["checks"].append({"after": source["id"], "run_id": item["id"],
                                                 "index": index, "code": result["code"],
                                                 "candidate": candidate, "check_sha256": _digest(argv),
                                                 "log_ref": result.get("log_ref")})
                        if result["code"] or revision(tree) != candidate or git(tree, "status", "--porcelain"):
                            raise IntegrationBlocked("acceptance_failed", "Combined acceptance check failed or edited the worktree")
                save_json(directory / "report.json", report)
            assert_project_current(repo, base, paths)
            report.update(status="verified", head=git(tree, "rev-parse", "HEAD"))
        except IntegrationBlocked as error:
            report.update(status="blocked", blocker_code=error.code, message=str(error))
        except (OSError, RuntimeError, ValueError) as error:
            report.update(status="blocked", blocker_code="integration_error",
                          message=redact(str(error), secrets_from_environ())[:1000])
        save_json(directory / "report.json", report)
        return report
