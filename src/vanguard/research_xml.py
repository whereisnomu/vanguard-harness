"""Selective, provenance-preserving XML projections of research ledgers."""

from pathlib import Path
from xml.etree import ElementTree as ET

from .knowledge_catalog import read_document
from .research import _records, validate_workspace
from .xml_context import _serialize, _text


def research_xml(workspace, claim_ids=()):
    root = Path(workspace).expanduser().resolve()
    # Bound ledger inputs before the existing workspace validator reads them.
    for name in ("sources.jsonl", "claims.jsonl", "events.jsonl", "state.json", "synthesis.md"):
        read_document(root / name, 4 * 1024 * 1024)
    validated = validate_workspace(root)
    sources = {row["id"]: row for row in _records(root / "sources.jsonl")}
    claims = {row["id"]: row for row in _records(root / "claims.jsonl")}
    wanted = set(claim_ids) if claim_ids else set(claims)
    if unknown := wanted - claims.keys():
        raise ValueError("Unknown claim: " + ", ".join(sorted(unknown)))
    if len(wanted) > 2000:
        raise ValueError("Research export exceeds claim limit")
    selected = [claims[key] for key in sorted(wanted)]
    source_ids = {item["source_id"] for claim in selected for item in claim.get("evidence", [])}
    document = ET.Element("research_evidence", {"version": "1", "workspace": validated["id"]})
    source_nodes = ET.SubElement(document, "sources")
    for key in sorted(source_ids):
        source = sources[key]
        node = ET.SubElement(source_nodes, "source", {"id": key, "type": source["source_type"],
                             "trust": source["trust_level"], "accessed": _text(source["accessed_at"])})
        for field in ("title", "publisher", "url", "publication_date", "sha256"):
            if source.get(field):
                ET.SubElement(node, field).text = _text(source[field])
    claim_nodes = ET.SubElement(document, "claims")
    for claim in selected:
        node = ET.SubElement(claim_nodes, "claim", {"id": claim["id"], "assessment": claim["assessment"],
                             "confidence": claim["confidence"], "fact": "false"})
        ET.SubElement(node, "text").text = _text(claim["text"])
        for item in claim.get("evidence", []):
            ET.SubElement(node, "evidence", {"source_ref": item["source_id"], "relation": item["relation"],
                          "locator": _text(item["locator"])})
    content = _serialize(document)
    if len(content.encode("utf-8")) > 4 * 1024 * 1024:
        raise ValueError("Research export exceeds XML byte limit")
    return content
