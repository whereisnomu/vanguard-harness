import hashlib
import json
import subprocess

import pytest

from vanguard.citations import verify_citations
from vanguard.data_policy import explain_routes
from vanguard.plan_revision import revise_plan


def plan():
    return {"version": 1, "name": "example", "spec": "Create a file",
            "risk_review": {"risk": "low", "human_gate_required": False},
            "tasks": [{"id": "one", "title": "Create", "prompt": "Create file",
                       "paths": ["a.txt"], "checks": [["git", "diff", "--check"]]}],
            "integration_checks": [["git", "diff", "--check"]]}


def test_citations_bind_lines_to_commit_not_working_copy(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path).decode().strip()

    git("init")
    (tmp_path / "a.txt").write_bytes(b"first\nsecond\n")
    git("add", "a.txt")
    git("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "base")
    (tmp_path / "a.txt").write_text("changed", encoding="utf-8")
    digest = hashlib.sha256(b"second\n").hexdigest()
    result = verify_citations(tmp_path, "HEAD", [
        {"id": "ok", "path": "a.txt", "start_line": 2, "end_line": 2, "sha256": digest},
        {"id": "bad", "path": "a.txt", "start_line": 3, "end_line": 3},
        {"id": "escape", "path": "../a.txt", "start_line": 1, "end_line": 1},
    ], [{"id": "linked", "citation_ids": ["ok"]},
        {"id": "missing", "citation_ids": ["bad"]}])
    assert [r["status"] for r in result["citations"]] == ["verified", "invalid", "invalid"]
    assert [r["status"] for r in result["claims"]] == ["linked", "unsupported"]
    assert not result["ok"]


def test_policy_explains_routes_without_credentials_or_endpoint_secrets():
    routes = {"implementer": {"backend": "local", "base_url": "http://127.0.0.1:1234/v1",
                              "key_env": "SECRET"},
              "researcher": {"backend": "hermes", "provider": "example"}}
    result = explain_routes(plan(), routes)
    assert result["tasks"][0]["boundary"] == "loopback_endpoint"
    assert "SECRET" not in json.dumps(result)
    assert "127.0.0.1" not in json.dumps(result)


def test_configured_policy_blocks_external_routes_and_class_downgrades():
    from vanguard.data_policy import enforce_policy, explain_routes

    policy = {"data_class": "confidential", "allowed_boundaries": ["loopback_endpoint"]}
    routes = {"implementer": {"backend": "local"}}
    assert enforce_policy(plan(), routes, policy)["enforcement"] == "allowed"
    routes["implementer"] = {"backend": "codex"}
    assert explain_routes(plan(), routes, policy)["enforcement"] == "blocked"
    with pytest.raises(ValueError, match="blocked"):
        enforce_policy(plan(), routes, policy)
    downgraded = {**plan(), "control_plane": {"data_class": "public"}}
    with pytest.raises(ValueError, match="classification|data class"):
        enforce_policy(downgraded, routes, policy)


def test_cli_blocks_forbidden_worker_before_start(tmp_path, capsys):
    from vanguard.cli import main

    config = tmp_path / "harness.toml"
    config.write_text(
        'default_profile = "remote"\n[profiles.remote]\nbackend = "local"\n'
        'base_url = "https://example.com/v1"\n[data_policy]\n'
        'data_class = "internal"\nallowed_boundaries = ["loopback_endpoint"]\n',
        encoding="utf-8",
    )
    saved = tmp_path / "plan.json"
    saved.write_text(json.dumps(plan()), encoding="utf-8")
    run = tmp_path / "run"
    assert main(["--config", str(config), "run", str(saved), "--repo", str(tmp_path),
                 "--run-dir", str(run)]) == 1
    assert "blocked" in capsys.readouterr().err
    assert not run.exists()


def test_revision_is_a_new_review_required_plan():
    original = plan()
    candidate = plan()
    candidate["spec"] = "Create a file with new evidence"
    revised = revise_plan(original, candidate, "New test evidence", ["tests/test_a.py:2"])
    assert original["spec"] == "Create a file"
    assert revised["revision"]["parent_sha256"]
    assert revised["risk_review"]["human_gate_required"] is True
    from vanguard.gate import evaluate
    assert evaluate(revised)["required"]
    with pytest.raises(ValueError):
        revise_plan(original, original, "No change", [])


def test_prepared_revision_keeps_parent_and_requires_new_review(tmp_path):
    from vanguard.launcher import create_project
    from vanguard.mcp_server import VanguardMCPService
    from vanguard.plan_revision import prepare_revision
    from vanguard.process import git
    from vanguard.storage import save_json

    repo = create_project(tmp_path / "project")
    root = tmp_path / "harness"
    parent = root / ".vanguard" / "jobs" / "a1b2c3d4e5f6"
    parent.mkdir(parents=True)
    original = plan()
    save_json(parent / "plan.json", original)
    content = (parent / "plan.json").read_bytes()
    save_json(parent / "lifecycle.json", {
        "repo": str(repo), "base_head": git(repo, "rev-parse", "HEAD"),
        "plan_sha256": hashlib.sha256(content).hexdigest(), "backend": "test", "phase": "running",
    })
    candidate = plan()
    candidate["spec"] = "Create a file with the observed fix"
    new_job, revised = prepare_revision(parent, candidate, "Observed failure", ["test:42"])
    assert (parent / "plan.json").read_bytes() == content
    assert new_job != parent and revised["revision"]["parent_sha256"]
    service = VanguardMCPService(root=root)
    assert service.run_task(new_job.name)["status"] == "approval_required"
    revised["risk_review"]["human_gate_required"] = False
    from vanguard.gate import evaluate
    assert evaluate(revised)["required"]


def test_cli_policy_and_revision_do_not_start_a_worker(tmp_path, capsys):
    from vanguard.cli import main

    parent, candidate, output = (tmp_path / name for name in ("parent.json", "candidate.json", "new.json"))
    parent.write_text(json.dumps(plan()), encoding="utf-8")
    changed = plan()
    changed["spec"] = "Create a file after review"
    candidate.write_text(json.dumps(changed), encoding="utf-8")
    config = tmp_path / "harness.toml"
    config.write_text('default_profile = "local"\n[profiles.local]\nbackend = "local"\n', encoding="utf-8")
    assert main(["--config", str(config), "explain-policy", "--plan", str(parent)]) == 0
    assert json.loads(capsys.readouterr().out)["tasks"][0]["boundary"] == "loopback_endpoint"
    args = ["revise-plan", "--parent", str(parent), "--candidate", str(candidate),
            "--reason", "New evidence", "--evidence", "test:42", "--out", str(output)]
    assert main(args) == 0
    assert json.loads(output.read_text(encoding="utf-8"))["revision"]["changes"]["fields"]
    assert main(args) == 1
