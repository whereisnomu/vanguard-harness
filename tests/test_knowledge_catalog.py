import json
import os
from xml.etree import ElementTree as ET

import pytest

from vanguard.cli import main
from vanguard.knowledge import knowledge_xml
from vanguard.knowledge_catalog import build_catalog, find_documents
from vanguard.practices import practice_entries
from vanguard.xml_context import worker_xml


def test_catalog_find_returns_bounded_metadata_and_validates_entries(tmp_path, capsys):
    source, output = tmp_path / "source", tmp_path / "output"
    source.mkdir()
    (source / "xml-a.md").write_text("# A\nPrivate body", encoding="utf-8")
    (source / "xml-b.md").write_text("# B\nOther body", encoding="utf-8")
    (source / "other.md").write_text("# Other", encoding="utf-8")
    build_catalog(source, output)
    catalog = (output / "catalog.xml").read_bytes()
    result = find_documents(catalog, "XML", 1)
    assert result["total"] == 2 and result["truncated"]
    assert result["matches"][0]["source"] == "xml-a.md"
    assert "Private body" not in json.dumps(result)
    assert find_documents(catalog, "xml-b")["matches"][0]["source"] == "xml-b.md"
    assert main(["knowledge", "find", "--catalog", str(output / "catalog.xml"),
                 "--query", "xml", "--limit", "1"]) == 0
    assert json.loads(capsys.readouterr().out) == result
    for query, limit in (("", 1), ("xml", 0), ("xml", 51)):
        with pytest.raises(ValueError):
            find_documents(catalog, query, limit)
    root = ET.fromstring(catalog)
    root[0].set("href", "../outside.xml")
    with pytest.raises(ValueError, match="Invalid"):
        find_documents(ET.tostring(root), "xml")
    root = ET.fromstring(catalog)
    root.append(root[0])
    with pytest.raises(ValueError, match="Invalid"):
        find_documents(ET.tostring(root), "xml")
    with pytest.raises(ValueError):
        find_documents(b'<!DOCTYPE x [<!ENTITY x "x">]><knowledge_catalog version="1"/>', "xml")


def test_catalog_is_deterministic_and_detects_staleness(tmp_path):
    source, output = tmp_path / "source", tmp_path / "output"
    source.mkdir()
    (source / "a.md").write_bytes(b"# A\r\nhello\r\n")
    (source / ".hidden").mkdir()
    (source / ".hidden" / "ignored.md").write_text("hidden", encoding="utf-8")
    assert build_catalog(source, output)["documents"] == 1
    assert build_catalog(source, output, check=True)["status"] == "valid"
    catalog = ET.parse(output / "catalog.xml").getroot()
    assert catalog[0].get("source") == "a.md"
    with pytest.raises(ValueError, match="new or empty"):
        build_catalog(source, output)
    (source / "a.md").write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="stale"):
        build_catalog(source, output, check=True)
    with pytest.raises(ValueError, match="outside"):
        build_catalog(source, source / "output")


def test_catalog_can_live_in_excluded_project_cache(tmp_path):
    (tmp_path / "source.md").write_text("# Source\n", encoding="utf-8")
    output = tmp_path / ".vanguard" / "knowledge"
    assert build_catalog(tmp_path, output)["documents"] == 1
    assert build_catalog(tmp_path, output, check=True)["status"] == "valid"


def test_catalog_rejects_hardlinked_documents(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    original = tmp_path / "outside.md"
    original.write_text("outside", encoding="utf-8")
    try:
        os.link(original, source / "linked.md")
    except OSError:
        pytest.skip("Hardlinks are unavailable on this filesystem")
    with pytest.raises(ValueError, match="Hardlinked"):
        build_catalog(source, tmp_path / "output")


def test_cli_export_validate_select(tmp_path, capsys):
    source, route, xml = (tmp_path / name for name in ("spec.md", "route.json", "spec.xml"))
    source.write_text("# Global\nAlways\n# A {#A}\nOnly A\n# B {#B}\nOnly B\n", encoding="utf-8")
    route.write_text(json.dumps({"version": 1, "sections": {"A": {"tasks": ["alpha"]},
                                                        "B": {"tasks": ["beta"]}}}), encoding="utf-8")
    assert main(["knowledge", "export", "--input", str(source), "--id", "spec", "--output", str(xml),
                 "--routing", str(route), "--task-id", "alpha", "--task-id", "beta"]) == 0
    assert main(["knowledge", "validate", "--input", str(xml)]) == 0
    capsys.readouterr()
    assert main(["knowledge", "index", "--input", str(xml)]) == 0
    index = json.loads(capsys.readouterr().out)
    assert index["sections"] == [{"id": "global", "title": "Global"}, {"id": "A", "title": "A"},
                                 {"id": "B", "title": "B"}]
    assert main(["knowledge", "select", "--input", str(xml), "--task", "beta"]) == 0
    assert [s["id"] for s in json.loads(capsys.readouterr().out)] == ["global", "B"]
    assert main(["knowledge", "read", "--input", str(xml), "--section", "B"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["id"] == "spec" and [s["id"] for s in result["sections"]] == ["B"]
    assert "Only A" not in result["sections"][0]["text"]
    assert main(["knowledge", "read", "--input", str(xml), "--section", "missing"]) != 0
    assert main(["knowledge", "export", "--input", str(source), "--id", "spec", "--output", str(xml)]) != 0


def test_selected_practices_are_addressable_and_scoped():
    assert [p["id"] for p in practice_entries(["tdd"])] == ["behavior-red-green"]
    assert practice_entries(["unknown"]) == []
    root = ET.fromstring(worker_xml({"id": "test"}, {"spec": "spec"},
                                    practices=[{"name": "tdd", "content": "full instructions"}]))
    assert root.find("practice_guidance/practice").get("id") == "behavior-red-green"
    assert "full instructions" in ET.tostring(root, encoding="unicode")


def test_scoped_workflow_detects_knowledge_tampering(tmp_path):
    from vanguard.intake_workflow import verify_workflow, write_workflow

    plan = {"spec": "# A {#A}\nhello\n# B {#B}\nworld\n",
            "spec_routing": {"version": 1, "sections": {"A": {"tasks": ["alpha"]},
                                                       "B": {"tasks": ["beta"]}}},
            "tasks": [{"id": "alpha", "paths": ["src/a.py"]}, {"id": "beta", "paths": ["src/b.py"]}]}
    write_workflow(tmp_path, plan, {"requirements": {}}, "plan-hash")
    verify_workflow(tmp_path, plan, "plan-hash")
    (tmp_path / "knowledge.xml").write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="knowledge changed"):
        verify_workflow(tmp_path, plan, "plan-hash")
    assert knowledge_xml(plan["spec"], "specification", plan["spec_routing"], ["alpha", "beta"])
