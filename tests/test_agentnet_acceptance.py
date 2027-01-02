import json
import sys

import pytest

from vanguard import knowledge_catalog as catalog
from vanguard.cli import main
from vanguard.process import run


def test_requirement_to_verified_context(tmp_path, capsys):
    (tmp_path / "AGENTS.md").write_text("Keep rules")
    (tmp_path / "billing.md").write_text("# Charge {#R1}\n")
    code = tmp_path / "pay.py"
    code.write_text("# implements: R1\ndef charge(): return 1\n")
    test = "test_pay.py::test_charge"
    (tmp_path / "test_pay.py").write_text(
        "from pay import charge\ndef test_charge(): assert charge() == 1\n"
    )
    output = tmp_path / ".vanguard" / "agentnet"
    catalog.build_catalog(tmp_path, output)
    index = (output / "catalog.xml").read_bytes()
    hit, = catalog.find_documents(index, "billing")["matches"]
    assert main(["knowledge", "find", "--catalog", str(output / "catalog.xml"),
                 "--query", hit["id"]]) == 0
    assert json.loads(capsys.readouterr().out)["matches"] == [hit]
    initial = catalog.trace_catalog(tmp_path, "R1")
    assert initial["test_calls"][0]["from"] == test

    def approved(root):
        return run([sys.executable, "-m", "pytest", "-q", "-rA", test], root, 30)

    def context(record):
        report = catalog.context_catalog(tmp_path, "R1", budget=2048, evidence=[record])
        assert report["used"] == len(report["context"].encode()) <= 2048
        payload = json.loads(report["context"])
        assert payload["AGENTS.md"] == "Keep rules"
        nodes = {item["id"]: item for item in payload["data"]}
        assert {"R1", "pay.charge", test} <= nodes.keys()
        return nodes[test]["evidence"]["status"], nodes["pay.charge"]["text"]

    code.write_text("# implements: R1\ndef charge(): return 999\n")
    impact = catalog.impact_catalog(tmp_path, "pay.py", revision=initial["revision"])
    assert impact["previous"] == "stale"
    affected = {item["id"]: item for item in impact["affected"]}
    assert affected["R1"]["path"] and affected[test]["path"]
    assert affected[test]["evidence"]["status"] == "absent"
    failed = catalog.observe_pytest(tmp_path, test, approved)
    assert failed.code == 1 and failed.revision == impact["revision"]
    assert context(failed) == ("failed", "def charge(): return 999")

    code.write_text("# implements: R1\ndef charge(): return 1 + 0\n")
    assert context(failed)[0] == "stale"
    passed = catalog.observe_pytest(tmp_path, test, approved)
    assert passed.code == 0 and passed.revision != failed.revision
    assert context(passed) == ("passed", "def charge(): return 1 + 0")
    assert catalog.build_catalog(tmp_path, output, check=True)["status"] == "valid"
    (tmp_path / "billing.md").write_text("# Charge card {#R1}\n")
    with pytest.raises(ValueError, match="stale"):
        catalog.build_catalog(tmp_path, output, check=True)
