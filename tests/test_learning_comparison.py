import json

import pytest

from vanguard.cli import main
from vanguard.learning_episodes import METRICS, EpisodeStore, fingerprint


@pytest.fixture
def project(tmp_path):
    config = tmp_path / "harness.toml"
    config.touch()
    repo = tmp_path / "project"
    repo.mkdir()
    return ["--config", str(config), "learn"], repo, EpisodeStore(tmp_path / ".vanguard/learning", repo)


def episode(store, number, *, evidence_class="fixture", outcome="accepted", metrics=None, candidate=False):
    facts = {
        "run_id": f"{number:012x}", "task_id": "test", "attempt": 1,
        "category": "implementation", "strategy": "implementer",
        "route_sha256": ("c" if candidate else "a") * 64,
        "strategy_sha256": ("d" if candidate else "b") * 64,
        "served_model_version_sha256": None, "evidence_class": evidence_class,
        "verification": "verified" if outcome == "accepted" else "unverified",
        "outcome": outcome, "evidence_ref": f".vanguard/runs/{number:012x}/evaluation/test/1.json",
        "checks": {"passed": 1, "failed": 0},
        "metrics": dict.fromkeys(METRICS) | (metrics or {}), "vanguard_revision": "1.0.0",
    }
    return store.record(facts)


def invoke(project, capsys, command, *args):
    prefix, repo, _ = project
    try:
        status = main([*prefix, command, "--repo", str(repo), *args])
    except SystemExit as exc:
        status = exc.code
    output = capsys.readouterr()
    assert status == 0, output.err
    return json.loads(output.out), output.out


def test_outcomes_keep_classes_and_observed_metrics_separate(project, capsys):
    _, _, store = project
    fixture_id = episode(store, 1, metrics={"cost_usd": 0, "total_tokens": 0})
    episode(store, 2, evidence_class="live-route", outcome="rejected")
    episode(store, 3, evidence_class="unknown", outcome="unknown")

    report, first = invoke(project, capsys, "outcomes")
    assert invoke(project, capsys, "outcomes")[1] == first
    groups = {group["evidence_class"]: group for group in report["groups"]}
    fixture = groups["fixture"]
    assert fixture["category"] == "implementation"
    assert fixture["route_sha256"] == "a" * 64
    assert fixture["strategy_sha256"] == "b" * 64
    assert fixture["attempts"] == fixture["verified"] == fixture["accepted"] == 1
    assert fixture["metrics"]["cost_usd"] == {"observed": 1, "total": 0}
    assert fixture["metrics"]["total_tokens"] == {"observed": 1, "total": 0}
    assert fixture["metrics"]["duration_seconds"] == {"observed": 0, "total": None}
    assert fixture["observations"][0]["episode_id"] == fixture_id
    assert groups["live-route"]["rejected"] == 1
    assert groups["live-route"]["verified_coverage"] == 0
    assert groups["unknown"]["unknown"] == 1

def fixture_entry(number, *, outcome="accepted", metrics=None):
    return {
        "evidence_class": "fixture", "evidence_id": f"fixture-{number}",
        "observed_at": "2026-01-01T00:00:00Z", "expires_at": "2027-01-01T00:00:00Z",
        "fixture_only": True, "outcome": outcome, "metrics": metrics or {},
    }


def manifest(store, *scenarios):
    return {
        "schema_version": 1, "project_id": store.project_id, "as_of": "2026-12-01T00:00:00Z",
        "baseline": {"label": "control", "route_sha256": "a" * 64, "strategy_sha256": "b" * 64},
        "candidate": {"label": "trial", "route_sha256": "c" * 64, "strategy_sha256": "d" * 64},
        "scenarios": list(scenarios),
    }


def scenario(number, baseline, candidate):
    return {"scenario_id": f"case-{number}", "category": "implementation",
            "baseline": baseline, "candidate": candidate}


def compare(project, capsys, tmp_path, frozen):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(frozen), encoding="utf-8")
    return invoke(project, capsys, "compare", "--manifest", str(path))


def test_fixture_comparison_requires_two_pairs_and_is_repeatable(project, capsys, tmp_path):
    _, _, store = project
    case = scenario(1, fixture_entry(1, metrics={"cost_usd": 0}), fixture_entry(2, outcome="rejected"))
    frozen = manifest(store, case)
    sparse, first = compare(project, capsys, tmp_path, frozen)
    assert compare(project, capsys, tmp_path, frozen)[1] == first
    assert sparse["status"] == "insufficient"
    assert sparse["recommendation"] == "gather_evidence"

    frozen["scenarios"].append(scenario(2, fixture_entry(3), fixture_entry(4)))
    report, first = compare(project, capsys, tmp_path, frozen)
    strata = report["strata"]
    assert report["status"] == "sufficient"
    assert report["recommendation"] == "review"
    assert len(strata) == 1
    assert strata[0]["evidence_class"] == "fixture"
    assert strata[0]["eligible_pairs"] == 2
    assert strata[0]["baseline"]["metrics"]["cost_usd"] == {"observed": 1, "total": 0}
    assert strata[0]["candidate"]["rejected"] == 1
    assert report["proposal_eligible"] is False
    frozen["scenarios"].reverse()
    assert compare(project, capsys, tmp_path, frozen)[1] == first

def episode_ref(evidence_id, row=None, *, evidence_class="live-route", **overrides):
    return {
        "evidence_id": evidence_id, "evidence_class": evidence_class,
        "episode_sha256": fingerprint(row) if row is not None else "e" * 64,
        "observed_at": "2026-01-01T00:00:00Z", "expires_at": "2027-01-01T00:00:00Z",
    } | overrides


def test_comparison_resolves_only_pinned_compatible_project_episodes(project, capsys, tmp_path):
    _, _, store = project
    # Synthetic test store rows exercise the same contract as controller output.
    baseline = episode(store, 1, evidence_class="live-route")
    candidate = episode(store, 2, evidence_class="live-route", candidate=True)
    rejected = episode(store, 3, evidence_class="live-route", outcome="rejected")
    unknown = episode(store, 4, evidence_class="unknown", outcome="unknown")
    mismatch = episode(store, 5, evidence_class="live-route", candidate=True)
    changed = episode(store, 6, evidence_class="live-route")
    stale = episode(store, 7, evidence_class="live-route")
    duplicate = episode(store, 8, evidence_class="live-route")
    foreign_store = EpisodeStore(store.path.parent.parent, tmp_path / "other-project")
    foreign = episode(foreign_store, 1, evidence_class="live-route")
    report, _ = invoke(project, capsys, "outcomes")
    rows = {row["episode_id"]: row for group in report["groups"] for row in group["observations"]}

    frozen = manifest(
        store,
        scenario(1, episode_ref(baseline, rows[baseline]), episode_ref(candidate, rows[candidate])),
        scenario(2, fixture_entry(1), fixture_entry(2)),
        scenario(3, episode_ref(rejected, rows[rejected]), fixture_entry(3)),
        scenario(4, episode_ref(unknown, rows[unknown], evidence_class="unknown"), fixture_entry(4)),
        scenario(5, episode_ref(mismatch, rows[mismatch]), fixture_entry(5)),
        scenario(6, episode_ref(changed), fixture_entry(6)),
        scenario(7, episode_ref(stale, rows[stale], expires_at="2026-02-01T00:00:00Z"), fixture_entry(7)),
        scenario(8, episode_ref(duplicate, rows[duplicate]), fixture_entry(8)),
        scenario(9, episode_ref(duplicate, rows[duplicate]), fixture_entry(9)),
        scenario(10, episode_ref(foreign), fixture_entry(10)),
    )
    report, _ = compare(project, capsys, tmp_path, frozen)
    cases = {case["scenario_id"]: case["observations"] for case in report["scenarios"]}
    assert {key: pair["baseline"]["reason"] for key, pair in cases.items()} == {
        "case-1": None, "case-2": None, "case-3": "unverified", "case-4": "unknown",
        "case-5": "incompatible", "case-6": "conflicting", "case-7": "stale",
        "case-8": "conflicting", "case-9": "conflicting", "case-10": "missing",
    }
    assert {group["evidence_class"]: group["eligible_pairs"] for group in report["strata"]} == {
        "fixture": 1, "live-route": 1, "unknown": 0,
    }
    assert report["status"] == "insufficient"
    assert report["proposal_eligible"] is False

    extra_baseline = episode(store, 9, evidence_class="live-route")
    extra_candidate = episode(store, 10, evidence_class="live-route", candidate=True)
    report, _ = invoke(project, capsys, "outcomes")
    rows = {row["episode_id"]: row for group in report["groups"] for row in group["observations"]}
    frozen["scenarios"] = [frozen["scenarios"][0], scenario(
        11, episode_ref(extra_baseline, rows[extra_baseline]), episode_ref(extra_candidate, rows[extra_candidate]),
    )]
    report, _ = compare(project, capsys, tmp_path, frozen)
    assert report["proposal_eligible"] is True
    assert report["recommendation"] == "review"

@pytest.mark.parametrize("target", ["manifest", "arm", "scenario", "evidence", "metrics"])
def test_comparison_rejects_executable_fields(project, capsys, tmp_path, target):
    prefix, repo, store = project
    ref = fixture_entry(1)
    case = scenario(1, ref, fixture_entry(2))
    frozen = manifest(store, case)
    targets = {"manifest": frozen, "arm": frozen["baseline"], "scenario": case,
               "evidence": ref, "metrics": ref["metrics"]}
    marker = tmp_path / "ran"
    targets[target]["command"] = ["cmd", "/c", "type", "nul", ">", str(marker)]
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(frozen), encoding="utf-8")
    assert main([*prefix, "compare", "--repo", str(repo), "--manifest", str(path)]) == 1
    assert "Invalid" in capsys.readouterr().err
    assert not marker.exists()


def test_resolved_unknown_evidence_is_never_counted_as_live(project, capsys, tmp_path):
    _, _, store = project
    unknown = episode(store, 1, evidence_class="unknown", outcome="unknown")
    output, _ = invoke(project, capsys, "outcomes")
    row = output["groups"][0]["observations"][0]
    frozen = manifest(store, scenario(1, episode_ref(unknown, row), fixture_entry(2)))

    report, _ = compare(project, capsys, tmp_path, frozen)
    strata = {group["evidence_class"]: group for group in report["strata"]}
    assert "live-route" not in strata
    assert strata["unknown"]["baseline"]["unknown"] == 1
    assert report["scenarios"][0]["observations"]["baseline"]["reason"] == "incompatible"

def test_conflicting_episode_identity_cannot_be_reused_under_another_class(project, capsys, tmp_path):
    _, _, store = project
    baseline = episode(store, 1, evidence_class="live-route")
    candidate = episode(store, 2, evidence_class="live-route", candidate=True)
    output, _ = invoke(project, capsys, "outcomes")
    rows = {row["episode_id"]: row for group in output["groups"] for row in group["observations"]}
    frozen = manifest(
        store,
        scenario(1, episode_ref(baseline, rows[baseline]), episode_ref(candidate, rows[candidate])),
        scenario(2, episode_ref(baseline, rows[baseline], evidence_class="unknown"), fixture_entry(1)),
    )

    report, _ = compare(project, capsys, tmp_path, frozen)
    assert report["scenarios"][0]["observations"]["baseline"]["reason"] == "conflicting"
