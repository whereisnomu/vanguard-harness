"""Verify the frozen local-model repair evidence without running generated code."""

import collections
import hashlib
import itertools
import json
import statistics
import zipfile
from pathlib import Path

import pytest

RESULTS = Path(__file__).resolve().parents[1] / "integrated_autonomy" / "results"
ARCHIVE = RESULTS / "live-repair.zip"
SHA256 = "9a5494cd0f53583a1415c76aadcbcc86788a130c488911d10a7e0d5ef170a6c5"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_json(archive, name):
    return json.loads(archive.read(name))


def check_case(archive, prefix, manifest, arm, project, seed):
    row = read_json(archive, prefix + "observation.json")
    assert (row["arm"], row["project"], row["seed"]) == (arm, project, seed)
    assert row["revision"] == manifest["revisions"][arm]
    assert row["model"] == manifest["model"]
    assert row["initial"]["code"] != 0 and row["cost_usd"] is None
    usage = read_json(archive, prefix + "usage.json")
    calls = usage["usage_by_call"]
    assert usage["model"] == row["model"] and len(calls) == row["model_calls"]
    assert all(call["model"] == row["model"] for call in calls)
    for key in ("prompt_tokens", "completion_tokens"):
        assert row[key] == sum(call.get(key, 0) for call in calls)

    relative = "exercise.py" if project == "separate" else "src/vanguard/run_budget.py"
    initial = archive.read(prefix + "initial/" + relative)
    final = archive.read(prefix + "final/" + relative)
    old, new = (
        (b"return 4", b"return 3") if project == "separate"
        else (b"return self._remaining + 1", b"return self._remaining")
    )
    assert initial.count(old) == 1
    if row["status"] == "complete":
        assert row["final"]["code"] == 0
        assert final == initial.replace(old, new)
    else:
        assert row["status"] == "paused" and row["final"]["code"] != 0
        assert final == initial
    return row


def check_metrics(rows, metrics):
    successes = [r for r in rows if r["status"] == "complete" and r["final"]["code"] == 0]
    times = [r["seconds"] for r in rows]
    assert metrics["attempts"] == len(rows)
    assert metrics["confirmed"] == len(successes)
    assert metrics["false_successes"] == sum(
        r["status"] == "complete" and r["final"]["code"] != 0 for r in rows
    )
    assert metrics["statuses"] == dict(collections.Counter(r["status"] for r in rows))
    assert metrics["mean_seconds"] == pytest.approx(statistics.mean(times))
    assert metrics["seconds_stdev"] == pytest.approx(statistics.stdev(times))
    assert metrics["seconds_per_success"] == pytest.approx(sum(times) / len(successes))
    for key in ("model_calls", "prompt_tokens", "completion_tokens"):
        assert metrics[key] == sum(r[key] for r in rows)
    assert metrics["cost_usd"] is None


def test_frozen_local_model_repair():
    assert digest(ARCHIVE.read_bytes()) == SHA256
    report = json.loads((RESULTS / "live-repair.json").read_text(encoding="utf-8"))
    verdict = json.loads(Path(__file__).with_name("verdict.json").read_text(encoding="utf-8"))
    assert report["archive_sha256"] == verdict["live_repair_archive_sha256"] == SHA256
    assert report["live_acceptance_complete"] is False
    with zipfile.ZipFile(ARCHIVE) as archive:
        names = archive.namelist()
        assert len(names) == len(set(names))
        index = read_json(archive, "index.json")
        assert set(index) == set(names) - {"index.json"}
        assert all(digest(archive.read(name)) == checksum for name, checksum in index.items())
        assert set(report["experiments"]) == {"context16", "context32"}
        for label, experiment in report["experiments"].items():
            manifest = read_json(archive, label + "/manifest.json")
            assert manifest == experiment["manifest"]
            assert manifest["revisions"] == {
                "baseline": verdict["baseline"], "candidate": verdict["candidate"]
            }
            assert manifest["archive"] == verdict["archive_sha256"]
            assert manifest["scope"] == "repair only"
            for name, checksum in manifest["scripts"].items():
                assert digest(archive.read(label + "/" + name)) == checksum
            expected = set(itertools.product(("baseline", "candidate"), ("vanguard", "separate"), (7, 8, 9)))
            observed = set()
            rows = []
            for arm, project, seed in sorted(expected):
                prefix = f"{label}/{arm}-{project}-{seed}/"
                rows.append(check_case(archive, prefix, manifest, arm, project, seed))
                observed.add(prefix + "observation.json")
            assert observed == {n for n in names if n.startswith(label + "/") and n.endswith("/observation.json")}
            for arm in ("baseline", "candidate"):
                check_metrics([r for r in rows if r["arm"] == arm], experiment["metrics"][arm])
