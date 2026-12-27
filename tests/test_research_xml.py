import json
from xml.etree import ElementTree as ET

from vanguard.cli import main
from vanguard.launcher import create_project


def test_research_xml_selects_claims_and_preserves_contradictions(tmp_path, capsys):
    repo = create_project(tmp_path / "project")
    assert main(["research", "init", "--repo", str(repo), "--slug", "evidence",
                 "--question", "Which claims have evidence?"]) == 0
    capsys.readouterr()
    workspace = repo / "research" / "evidence"
    sources = [{"id": f"S-00{i}", "title": f"Source {i}", "url": f"https://example.org/{i}",
                "publisher": "Example", "source_type": "primary", "accessed_at": "2026-12-01",
                "trust_level": "high"} for i in (1, 2)]
    claims = [{"id": "C-001", "text": "A < B & C", "assessment": "mixed", "confidence": "medium",
               "evidence": [{"source_id": "S-001", "relation": "supports", "locator": "Section 1"},
                            {"source_id": "S-002", "relation": "contradicts", "locator": "Table 2"}]},
              {"id": "C-002", "text": "Unknown", "assessment": "unverified", "confidence": "low",
               "evidence": []}]
    for name, rows in (("sources", sources), ("claims", claims)):
        (workspace / f"{name}.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    assert main(["research", "export-xml", "--workspace", str(workspace), "--claim", "C-001"]) == 0
    root = ET.fromstring(capsys.readouterr().out)
    assert [node.get("id") for node in root.findall("./claims/claim")] == ["C-001"]
    assert root.findtext("./claims/claim/text") == "A < B & C"
    assert root.find("./claims/claim").get("fact") == "false"
    assert [node.get("relation") for node in root.findall("./claims/claim/evidence")] == ["supports", "contradicts"]
    assert len(root.findall("./sources/source")) == 2
    assert main(["research", "export-xml", "--workspace", str(workspace), "--claim", "C-999"]) == 1
    assert "Unknown claim" in capsys.readouterr().err
