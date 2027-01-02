import json

from vanguard.cli import main
from vanguard.knowledge_catalog import trace_catalog


def project(root):
    (root / "spec.md").write_text("# Charge {#R1}\n")
    (root / "pay.py").write_text("# implements: R1\ndef charge(): return 1\n")
    (root / "other.py").write_text("def untouched(): pass\n")
    (root / "test_pay.py").write_text(
        "from pay import charge\ndef test_charge(): assert charge() == 1\n"
    )


def test_impact_paths(tmp_path, capsys):
    project(tmp_path)
    args = ["knowledge", "impact", "--source", str(tmp_path), "--query", "R1"]
    try:
        code = main(args)
    except SystemExit as exc:
        code = exc.code
    assert code == 0
    report = json.loads(capsys.readouterr().out)
    assert report["revision"] == trace_catalog(tmp_path)["revision"]
    assert {n["id"] for n in report["affected"]} == {
        "R1", "pay.charge", "test_pay.py::test_charge"
    }
    test = report["affected"][-1]
    assert [e["basis"] for e in test["path"]] == ["explicit", "inferred"]
    assert test["evidence"]["status"] == "absent"


def test_real_check_tracks_revision(tmp_path):
    import sys

    from vanguard import knowledge_catalog as catalog
    from vanguard.process import run

    project(tmp_path)
    test = "test_pay.py::test_charge"

    def approved_check(root):
        return run([sys.executable, "-m", "pytest", "-q", "-rA", test], root, 30)

    def evidence(record):
        report = catalog.impact_catalog(tmp_path, "pay.py", evidence=[record])
        return next(n["evidence"] for n in report["affected"] if n["id"] == test)

    passed = catalog.observe_pytest(tmp_path, test, approved_check)
    assert passed.code == 0
    assert evidence(passed)["status"] == "passed"
    (tmp_path / "pay.py").write_text("# implements: R1\ndef charge(): return 999\n")
    assert evidence(passed)["status"] == "stale"
    failed = catalog.observe_pytest(tmp_path, test, approved_check)
    assert evidence(failed)["status"] == "failed"
    assert failed.code == 1


def test_cycle_limits_ambiguity_and_live_rebuild(tmp_path):
    from vanguard.knowledge_catalog import impact_catalog

    project(tmp_path)
    (tmp_path / "pay.py").write_text(
        "# implements: R1\ndef charge(): return fee()\ndef fee(): return charge() + charge()\n"
    )
    report = impact_catalog(tmp_path, "pay.charge")
    assert sorted(n["id"] for n in report["affected"]) == [
        "R1", "pay.charge", "pay.fee", "test_pay.py::test_charge"
    ]
    limited = impact_catalog(tmp_path, "pay.charge", limit=2)
    assert limited["truncated"] and limited["status"] == "partial"
    assert len(limited["affected"]) == 2
    (tmp_path / "other.py").write_text("def charge(): pass\n")
    ambiguous = impact_catalog(tmp_path, "charge")
    assert ambiguous["match"] == "ambiguous" and not ambiguous["affected"]
    (tmp_path / "pay.py").write_text("def charge(")
    current = impact_catalog(tmp_path, "R1", revision=report["revision"])
    assert current["previous"] == "stale" and current["status"] == "partial"
    assert [n["id"] for n in current["affected"]] == ["R1"]


def test_untrusted_json_cannot_confirm_behavior(tmp_path):
    import pytest

    from vanguard.knowledge_catalog import impact_catalog

    project(tmp_path)
    forged = dict(test="test_pay.py::test_charge", status="passed", code=0,
                  revision=trace_catalog(tmp_path)["revision"])
    with pytest.raises(ValueError, match="observe_pytest"):
        impact_catalog(tmp_path, "R1", evidence=[forged])
