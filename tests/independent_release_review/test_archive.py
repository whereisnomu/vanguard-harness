"""Verify the frozen comparison without importing its reporting implementation."""

import hashlib
import io
import itertools
import json
import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "tests" / "integrated_autonomy" / "results"
ARCHIVE = RESULTS / "paired-acceptance.zip"
ARCHIVE_SHA256 = "eb1d726583ffd41478afb6e9d254ee7cf1d1fe3fc2d04921a9f77789b19e3fc3"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def git(*args):
    return subprocess.run(
        ["git", "-C", str(ROOT), *args], capture_output=True, check=True, timeout=30
    ).stdout


def verify_source(data, revision):
    expected = None
    # A shallow checkout may omit the historical commits. The pinned archive
    # digest still protects the evidence in that case.
    if shutil.which("git"):
        available = subprocess.run(
            ["git", "-C", str(ROOT), "cat-file", "-e", revision + "^{commit}"],
            capture_output=True, timeout=30,
        ).returncode == 0
        if available:
            tree = git("ls-tree", "-r", "-z", revision, "--", "src/vanguard")
            expected = {}
            for entry in tree.split(b"\0"):
                if entry:
                    metadata, name = entry.split(b"\t", 1)
                    mode, kind, oid = metadata.split()
                    assert kind == b"blob" and mode in (b"100644", b"100755")
                    expected[name.decode()] = oid.decode()
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        assert archive.pax_headers["comment"] == revision
        actual = {}
        for member in archive:
            if member.isdir():
                continue
            assert member.isfile() and member.name not in actual
            contents = archive.extractfile(member).read()
            blob = b"blob %d\0" % len(contents) + contents
            actual[member.name] = hashlib.sha1(blob).hexdigest()
    assert actual
    if expected is not None:
        assert actual == expected


def verify_records(archive):
    manifest_data = archive.read("manifest.json")
    fingerprint = digest(manifest_data)
    assert archive.read("manifest.sha256").decode().strip() == fingerprint
    manifest = json.loads(manifest_data)
    for name, checksum in manifest["scripts"].items():
        assert digest(archive.read("controller/" + name)) == checksum
    for arm, checksum in manifest["archives"].items():
        data = archive.read(f"controller/{arm}.tar")
        assert digest(data) == checksum
        verify_source(data, manifest["revisions"][arm])

    rows = [json.loads(line) for line in archive.read("runs.jsonl").splitlines()]
    expected = {
        "/".join(map(str, item))
        for item in itertools.product(
            ("baseline", "candidate"), manifest["projects"], manifest["scenarios"],
            range(1, manifest["limits"]["repeats"] + 1),
        )
    }
    assert len(rows) == len(expected) and {row["id"] for row in rows} == expected
    names = archive.namelist()
    assert len(names) == len(set(names))
    for row in rows:
        assert row["manifest"] == fingerprint
        prefix = row["evidence"] + "/"
        files = {name[len(prefix):]: digest(archive.read(name))
                 for name in names if name.startswith(prefix) and not name.endswith("/")}
        assert files and all("/" not in name for name in files)
        assert digest(encoded(files)) == row["evidence_sha256"]
        observed = json.loads(archive.read(prefix + "observation.json"))
        assert observed == {k: v for k, v in row.items() if k not in ("evidence", "evidence_sha256")}
    return manifest, rows


def test_frozen_sources_observations_and_metrics():
    assert digest(ARCHIVE.read_bytes()) == ARCHIVE_SHA256
    with zipfile.ZipFile(ARCHIVE) as archive:
        manifest, rows = verify_records(archive)
        report = json.loads(archive.read("report.json"))
    assert report == json.loads((RESULTS / "report.json").read_text(encoding="utf-8"))
    assert manifest["backend"] == "fixture" and manifest["model"] is None
    assert report["fixture_acceptance_complete"] is True
    assert report["acceptance_complete"] is False
    assert report["live_acceptance"] == "not_run"
    assert report["expected"] == report["observed"] == len(rows) == 72
    verdict = json.loads((Path(__file__).parent / "verdict.json").read_text(encoding="utf-8"))
    assert verdict["archive_sha256"] == ARCHIVE_SHA256
    assert verdict["baseline"] == manifest["revisions"]["baseline"]
    assert verdict["candidate"] == manifest["revisions"]["candidate"]
    assert verdict["release_approved"] is False and verdict["recommendation"] == "blocked"
    assert verdict["live_acceptance"] == report["live_acceptance"]
    for arm, successes in (("baseline", 12), ("candidate", 24)):
        selected = [r for r in rows if r["variant"] == arm]
        completed = [r for r in selected if r["status"] == "complete"]
        assert len(selected) == 36 and len(completed) == successes
        assert all(r["oracle_pass"] is True for r in completed)
        assert all(r["cost_usd"] is None for r in selected)
        for project, scenario in itertools.product(manifest["projects"], manifest["scenarios"]):
            group = [r for r in selected if (r["project"], r["scenario"]) == (project, scenario)]
            summary = report["groups"][f"{arm}/{project}/{scenario}"]
            successes_in_group = sum(r["status"] == "complete" and r["oracle_pass"] is True for r in group)
            assert summary["autonomous"]["count"] == successes_in_group
            assert summary["autonomous"]["denominator"] == len(group)
            assert summary["unknown_cost"] == len(group)
            assert summary["false_success"]["count"] == sum(
                r["status"] == "complete" and r["oracle_pass"] is False for r in group
            )
            assert summary["confirmed_repairs"]["count"] == sum(
                r["defect_injected"] is True and r["corrected"] is True for r in group
            )
            if successes_in_group:
                assert summary["seconds_per_success"] == pytest.approx(
                    sum(r["seconds"] for r in group) / successes_in_group
                )
