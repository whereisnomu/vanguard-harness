import json
import shutil
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

import pytest

from vanguard import learning_proposals
from vanguard.cli import main
from vanguard.learning_episodes import EpisodeStore

from test_learning_comparison import episode, episode_ref, fixture_entry, invoke, manifest, scenario
from test_learning_comparison import project as project


def test_sufficient_fixture_evidence_cannot_create_a_proposal(project, tmp_path):
    _, repo, store = project
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest(
        store, scenario(1, fixture_entry(1), fixture_entry(2)),
        scenario(2, fixture_entry(3), fixture_entry(4)),
    )), encoding="utf-8")

    with pytest.raises(ValueError, match="ineligible"):
        learning_proposals.create_proposal(
            store.path.parent.parent, repo, path, "route", "Maintain acceptance", "Revert trial",
        )
    assert not store.path.parent.exists()


@pytest.fixture
def eligible_manifest(project, tmp_path, capsys):
    _, _, store = project
    ids = [episode(store, index, evidence_class="live-route", candidate=index % 2 == 0)
           for index in range(1, 5)]
    output, _ = invoke(project, capsys, "outcomes")
    rows = {row["episode_id"]: row for group in output["groups"] for row in group["observations"]}
    refs = [episode_ref(key, rows[key], observed_at="2020-01-01T00:00:00Z",
                        expires_at="2099-01-01T00:00:00Z") for key in ids]
    path = tmp_path / "manifest.json"
    frozen = manifest(store, scenario(1, *refs[:2]), scenario(2, *refs[2:]))
    frozen["as_of"] = "2021-01-01T00:00:00Z"
    path.write_text(json.dumps(frozen), encoding="utf-8")
    return path, ids


def propose(project, capsys, path, scope="route", rollback="Restore baseline"):
    return invoke(project, capsys, "propose", "--manifest", str(path), "--scope", scope,
                  "--acceptance", "Maintain acceptance", "--rollback", rollback)[0]


@pytest.mark.parametrize("scope", ["route", "workflow"])
def test_proposal_pins_full_comparison_and_criteria(project, eligible_manifest, capsys, scope):
    path, ids = eligible_manifest
    report, _ = invoke(project, capsys, "compare", "--manifest", str(path))
    proposal = propose(project, capsys, path, scope)

    assert proposal == propose(project, capsys, path, scope)
    assert proposal.get("scope") == scope
    for key in ("project_id", "baseline", "candidate", "minimum_sample_rule", "limitations",
                "manifest_sha256", "evidence_sha256"):
        assert proposal[key] == report[key]
    assert proposal["evidence_ids"] == sorted(ids)
    assert proposal["acceptance_criteria"] == "Maintain acceptance"
    assert proposal["rollback_criteria"] == "Restore baseline"
    assert len(proposal["proposal_sha256"]) == 64
    revised = propose(project, capsys, path, scope, rollback="Pause for review")
    assert revised["proposal_sha256"] != proposal["proposal_sha256"]


def review_args(path, proposal, decision="approve"):
    return ["--manifest", str(path), "--proposal-sha256", proposal["proposal_sha256"],
            "--evidence-sha256", proposal["evidence_sha256"], "--decision", decision]


def assert_review_error(project, capsys, args, expected):
    prefix, repo, _ = project
    assert main([*prefix, "review-proposal", "--repo", str(repo), *args]) == 1
    assert expected in capsys.readouterr().err


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_human_decision_has_exact_binding_and_idempotent_replay(project, eligible_manifest, capsys, decision):
    path, _ = eligible_manifest
    proposal = propose(project, capsys, path)
    args = review_args(path, proposal, decision)
    result, _ = invoke(project, capsys, "review-proposal", *args)
    assert result == {key: proposal[key] for key in ("project_id", "proposal_sha256", "evidence_sha256")} | {
        "decision": decision,
    }
    assert invoke(project, capsys, "review-proposal", *args)[0] == result
    opposite = {"approve": "reject", "reject": "approve"}[decision]
    assert_review_error(project, capsys, review_args(path, proposal, opposite), "conflicting decision")
    wrong_evidence = proposal | {"evidence_sha256": "0" * 64}
    assert_review_error(project, capsys, review_args(path, wrong_evidence), "evidence digest")


def test_review_rejects_a_changed_manifest_even_with_the_same_evidence(project, eligible_manifest, capsys):
    path, _ = eligible_manifest
    proposal = propose(project, capsys, path)
    frozen = json.loads(path.read_text(encoding="utf-8"))
    frozen["baseline"]["label"] = "renamed"
    path.write_text(json.dumps(frozen), encoding="utf-8")
    report, _ = invoke(project, capsys, "compare", "--manifest", str(path))
    assert report["evidence_sha256"] == proposal["evidence_sha256"]
    assert_review_error(project, capsys, review_args(path, proposal), "manifest or evidence changed")


def test_review_rejects_an_episode_changed_in_the_store(project, eligible_manifest, capsys):
    path, ids = eligible_manifest
    proposal = propose(project, capsys, path)
    args = review_args(path, proposal)
    invoke(project, capsys, "review-proposal", *args)
    _, _, store = project
    with closing(sqlite3.connect(store.path)) as db, db:
        (payload,) = db.execute("SELECT payload FROM episodes WHERE episode_id = ?", (ids[0],)).fetchone()
        row = json.loads(payload)
        row["metrics"]["total_tokens"] = 10
        # Simulate offline corruption that bypasses the normal append-only writer.
        db.execute("DROP TRIGGER episodes_no_update")
        db.execute("UPDATE episodes SET payload = ? WHERE episode_id = ?", (json.dumps(row), ids[0]))
    assert_review_error(project, capsys, args, "ineligible")


def test_review_rejects_expired_evidence_even_with_frozen_as_of(project, eligible_manifest, capsys, monkeypatch):
    path, _ = eligible_manifest
    proposal = propose(project, capsys, path)

    class FutureClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2099, 1, 1, tzinfo=timezone.utc)

    monkeypatch.setattr(learning_proposals, "datetime", FutureClock)
    assert_review_error(project, capsys, review_args(path, proposal), "stale")


def test_review_rejects_tampered_proposal_content(project, eligible_manifest, capsys):
    path, _ = eligible_manifest
    proposal = propose(project, capsys, path)
    _, _, store = project
    with closing(sqlite3.connect(store.path.with_name("strategy-proposals.sqlite3"))) as db, db:
        db.execute("UPDATE proposals SET payload = replace(payload, ?, ?)",
                   ("Restore baseline", "Skip rollback"))
    assert_review_error(project, capsys, review_args(path, proposal), "content or project")


def test_review_rejects_a_proposal_copied_from_another_project(project, eligible_manifest, capsys, tmp_path):
    path, _ = eligible_manifest
    proposal = propose(project, capsys, path)
    prefix, _, store = project
    other_repo = tmp_path / "other-project"
    other_repo.mkdir()
    other_store = EpisodeStore(store.path.parent.parent, other_repo)
    other_project = prefix, other_repo, other_store
    assert_review_error(other_project, capsys, review_args(path, proposal), "Unknown proposal")

    other_store.path.parent.mkdir()
    shutil.copyfile(store.path.with_name("strategy-proposals.sqlite3"),
                    other_store.path.with_name("strategy-proposals.sqlite3"))
    assert_review_error(other_project, capsys, review_args(path, proposal), "content or project")


def test_approval_writes_only_the_proposal_store(project, eligible_manifest, capsys, tmp_path):
    path, _ = eligible_manifest
    _, repo, _ = project
    (repo / "route.toml").write_text('route = "baseline"\n', encoding="utf-8")
    memory = tmp_path / ".vanguard/memory.sqlite3"
    with closing(sqlite3.connect(memory)) as db, db:
        db.execute("CREATE TABLE sentinel (value TEXT)")
        db.execute("INSERT INTO sentinel VALUES ('trusted memory')")

    def snapshot():
        return {file.relative_to(tmp_path): file.read_bytes() for file in tmp_path.rglob("*")
                if file.is_file() and file.name != "strategy-proposals.sqlite3"}

    before = snapshot()
    proposal = propose(project, capsys, path, "workflow")
    invoke(project, capsys, "review-proposal", *review_args(path, proposal))
    assert snapshot() == before
