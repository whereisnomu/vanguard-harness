import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from vanguard.process import git


FIXTURE = Path(__file__).parent / "fixtures/philosophical-perspective/request.json"


def invoke(cwd, *options, repo=".", input_path="request.json"):
    return subprocess.run(
        [sys.executable, "-m", "vanguard.cli", "research", "perspective",
         "--repo", str(repo), "--input", str(input_path), *options],
        cwd=cwd, capture_output=True, encoding="utf-8", timeout=10,
        env={**os.environ, "PYTHONPATH": str(FIXTURE.parents[3] / "src"), "PYTHONUTF8": "1"},
    )


def test_disabled_before_reading_input(tmp_path):
    result = invoke(tmp_path)
    assert (result.returncode, result.stdout) == (1, ""), result.stderr
    assert "disabled" in result.stderr
    assert list(tmp_path.iterdir()) == []


@pytest.fixture
def project(tmp_path):
    path = tmp_path / "project"
    path.mkdir()
    git(path, "init", "-b", "main")
    shutil.copyfile(FIXTURE, path / "request.json")
    return path


def test_cli_publishes_review_only_report(project):
    result = invoke(project, "--enable")
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["review_status"] == "review_only"
    assert report["schema_version"] == 1
    assert Path(report["project_root"]) == project.resolve()
    assert json.loads((project / report["report_path"]).read_text(encoding="utf-8")) == report
    assert list(report["perspectives"]) == [
        "philosophical", "historical", "political", "social", "cultural",
        "linguistic_philological", "legal", "ethical", "economic", "religious", "regional",
    ]
    packet = read_packet(project)
    assert report["sources"] == packet["sources"]
    assert "echo executed > injected.txt" in report["sources"][0]["source_criticism"]
    assert not (project / "injected.txt").exists()
    assert report["historical_reasoning"] == packet["historical_reasoning"]
    assert {c["type"] for c in report["claims"]} == {"observation", "interpretation", "value_judgement"}
    assert [c["assessment"] for c in report["claims"]] == [
        "supported", "mixed", "supported", "supported", "unverified",
    ]
    for actual, expected in zip(report["claims"], packet["claims"], strict=True):
        assert {key: value for key, value in actual.items() if key != "assessment"} == expected
    cards = report["perspectives"]
    assert {name: card["decision"] for name, card in cards.items()} == {
        "philosophical": "abstain", "historical": "abstain", "political": "abstain",
        "social": "abstain", "cultural": "abstain", "linguistic_philological": "escalate",
        "legal": "abstain", "ethical": "answer", "economic": None,
        "religious": "abstain", "regional": "abstain",
    }
    assert cards["historical"]["status"] == "insufficient_evidence"
    assert cards["ethical"]["status"] == "supported"
    assert cards["economic"]["status"] == "not_applicable"
    assert report["decision"] == "escalate"

    subdir = project / "sub"
    subdir.mkdir()
    repeated = invoke(subdir, "--enable", repo="..")
    assert repeated.returncode == 0, repeated.stderr
    second = json.loads(repeated.stdout)
    for key in ("report_id", "report_path"):
        assert second.pop(key) != report.pop(key)
    assert second == report
    assert len(list(report_directory(project).glob("*.json"))) == 2


def read_packet(project):
    return json.loads((project / "request.json").read_text(encoding="utf-8"))


def write_packet(project, packet):
    (project / "request.json").write_text(json.dumps(packet), encoding="utf-8")


def report_directory(project):
    return project / ".vanguard/research/perspectives"


def rejected(result, code):
    assert (result.returncode, result.stdout) == (1, ""), result.stderr
    assert result.stderr.startswith(f"{code}:")


@pytest.mark.parametrize("defect", ["unknown_source", "missing_locator", "version", "duplicate_key", "approval"])
def test_invalid_packet_cannot_publish(project, defect):
    packet = read_packet(project)
    evidence = packet["claims"][0]["evidence"][0]
    if defect == "unknown_source":
        evidence["source_id"] = "S-999"
    elif defect == "missing_locator":
        del evidence["locator"]
    elif defect == "version":
        packet["schema_version"] = True
    elif defect == "approval":
        packet["review_status"] = "approved"
    write_packet(project, packet)
    if defect == "duplicate_key":
        path = project / "request.json"
        path.write_text('{"schema_version": 1,' + path.read_text(encoding="utf-8")[1:], encoding="utf-8")
    rejected(invoke(project, "--enable"), "invalid_input")
    assert not report_directory(project).exists()


def test_scope_refuses_other_roots_and_paths(project, tmp_path):
    foreign = tmp_path / "foreign"
    nested = project / "nested"
    for path in (foreign, nested):
        path.mkdir()
        git(path, "init", "-b", "main")
        shutil.copyfile(FIXTURE, path / "request.json")
    for repo, input_path in [
        (foreign, "request.json"),
        (".", "../foreign/request.json"),
        (".", foreign / "request.json"),
        (".", "nested/request.json"),
        (nested, "nested/request.json"),
    ]:
        rejected(invoke(project, "--enable", repo=repo, input_path=input_path), "scope_violation")
    for path in (project, foreign, nested):
        assert not report_directory(path).exists()


def link_directory(link, target):
    if os.name == "nt":
        import _winapi
        try:
            _winapi.CreateJunction(str(target), str(link))
        except PermissionError:
            if link.is_dir():
                link.rmdir()
            try:
                link.symlink_to(target, target_is_directory=True)
            except OSError as exc:
                if exc.winerror not in (5, 1314):
                    raise
                pytest.skip("Windows does not allow junction or symlink creation")
    else:
        link.symlink_to(target, target_is_directory=True)


def test_scope_refuses_linked_input_and_output(project, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    shutil.copyfile(FIXTURE, outside / "request.json")
    link_directory(project / "alias", outside)
    rejected(invoke(project, "--enable", input_path="alias/request.json"), "scope_violation")
    assert not report_directory(project).exists()
    link_directory(project / ".vanguard", outside)
    rejected(invoke(project, "--enable"), "scope_violation")
    assert sorted(p.name for p in outside.iterdir()) == ["request.json"]


def test_scope_refuses_output_inside_nested_worktree(project):
    nested = project / ".vanguard/research"
    nested.mkdir(parents=True)
    git(nested, "init", "-b", "main")
    rejected(invoke(project, "--enable"), "scope_violation")
    assert not report_directory(project).exists()


def test_write_failure_leaves_no_partial_report(project):
    blocker = project / ".vanguard"
    blocker.write_text("keep", encoding="utf-8")
    rejected(invoke(project, "--enable"), "write_failed")
    assert blocker.read_text(encoding="utf-8") == "keep"
    assert not report_directory(project).exists()


def test_promotion_and_opt_out_leave_trusted_material_untouched(project):
    memory = project / ".vanguard/memory.sqlite3"
    kb = project / "kb/record.json"
    for path, contents in [(memory, b"memory snapshot"), (kb, b"kb snapshot")]:
        path.parent.mkdir()
        path.write_bytes(contents)
    before = {p: p.read_bytes() for p in (memory, kb)}
    rejected(invoke(project, "--enable", "--promote", input_path="missing.json"), "review_required")
    rejected(invoke(project, "--promote", input_path="missing.json"), "disabled")
    packet = read_packet(project)
    packet["review_status"] = "approved"
    write_packet(project, packet)
    rejected(invoke(project, "--enable"), "invalid_input")
    assert {p: p.read_bytes() for p in before} == before
    assert not report_directory(project).exists()
