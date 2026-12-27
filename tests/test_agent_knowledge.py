import hashlib
from xml.etree import ElementTree as ET

import pytest

from vanguard.contracts import ContractError, validate

from vanguard.knowledge import (knowledge_xml, read_knowledge, select_sections, split_sections,
                                validate_routing, verify_scoped_artifacts)
from vanguard.xml_context import worker_xml


SPEC = "# Rules\r\nAll tasks obey this.\r\n# Alpha {#REQ-A}\r\nAlpha & <data>.\r\n# Beta {#REQ-B}\r\nBeta.\r\n"
ROUTING = {"version": 1, "sections": {"REQ-A": {"tasks": ["alpha"], "depends_on": ["REQ-B"]},
                                      "REQ-B": {"tasks": ["beta"]}}}


@pytest.mark.parametrize("routed", [False, True])
@pytest.mark.parametrize("invalid_task", [0, 1])
def test_red_checks_are_validated_for_every_task(routed, invalid_task):
    tasks = [{"id": key, "title": key, "prompt": key, "paths": [f"{key}.py"],
              "checks": [["{python}", "-c", "pass"]]} for key in ("alpha", "beta")]
    tasks[invalid_task]["red"] = {"check": 9, "contains": "failure"}
    plan = {"version": 1, "name": "test", "spec": SPEC, "tasks": tasks,
            "integration_checks": [["{python}", "-c", "pass"]]}
    if routed:
        plan["spec_routing"] = ROUTING
    with pytest.raises(ContractError, match=tasks[invalid_task]["id"] + ": red"):
        validate(plan)


def test_sections_preserve_bytes_and_ignore_fenced_headings():
    source = SPEC + "```md\n# Not a section\n```\n"
    sections = split_sections(source)
    assert [s["id"] for s in sections] == ["rules", "REQ-A", "REQ-B"]
    assert "".join(s["text"] for s in sections) == source
    root = ET.fromstring(knowledge_xml(source, "spec"))
    assert root.get("sha256") == hashlib.sha256(source.encode()).hexdigest()
    assert "".join(n.findtext("text") or "" for n in root.findall("entry")) == source
    assert read_knowledge(knowledge_xml(source, "document").encode())["text"] == source


def test_selection_includes_global_and_transitive_dependencies():
    assert [s["id"] for s in select_sections(SPEC, ROUTING, "alpha", ["alpha", "beta"])] == [
        "rules", "REQ-A", "REQ-B"]
    assert [s["id"] for s in select_sections(SPEC, ROUTING, "beta", ["alpha", "beta"])] == ["rules", "REQ-B"]


@pytest.mark.parametrize("routing", [
    {"version": 1, "sections": {"missing": {"tasks": ["alpha"]}}},
    {"version": 1, "sections": {"REQ-A": {"tasks": ["missing"]}}},
    {"version": 1, "sections": {"REQ-A": {"tasks": ["alpha"], "depends_on": ["missing"]}}},
    {"version": 1, "sections": {"REQ-A": {"tasks": []}}},
])
def test_invalid_routing_is_rejected(routing):
    with pytest.raises(ValueError):
        validate_routing(SPEC, routing, ["alpha", "beta"])


def test_worker_context_only_scopes_when_explicit_and_full_spec_is_addressable(tmp_path):
    task = {"id": "beta"}
    context = {"spec": SPEC, "spec_routing": ROUTING, "task_ids": ["alpha", "beta"],
               "spec_path": str(tmp_path / "specification.md")}
    root = ET.fromstring(worker_xml(task, context))
    spec = root.find("specification")
    assert spec.get("sha256") == hashlib.sha256(SPEC.encode()).hexdigest()
    assert spec.get("href") == context["spec_path"]
    assert [s.get("id") for s in spec.findall("section")] == ["rules", "REQ-B"]
    assert all(s.get("status") == "spec" and s.get("fact") == "false" for s in spec.findall("section"))
    assert "Alpha &" not in ET.tostring(spec, encoding="unicode")
    assert ET.fromstring(worker_xml(task, {"spec": SPEC})).findtext("specification") == SPEC


def test_knowledge_roundtrip_and_tamper_detection():
    xml = knowledge_xml(SPEC, "spec", ROUTING, ["alpha", "beta"]).encode()
    result = read_knowledge(xml)
    assert result["text"] == SPEC
    assert result["routing"] == ROUTING
    with pytest.raises(ValueError):
        read_knowledge(xml.replace(b"Alpha &amp;", b"Changed &amp;"))
    with pytest.raises(ValueError):
        read_knowledge(b'<!DOCTYPE knowledge [<!ENTITY x "x">]>' + xml)


def test_cyclic_routing_and_duplicate_ids_rejected():
    with pytest.raises(ValueError, match="Cyclic"):
        validate_routing(SPEC, {"version": 1, "sections": {
            "REQ-A": {"tasks": ["alpha"], "depends_on": ["REQ-B"]},
            "REQ-B": {"tasks": ["beta"], "depends_on": ["REQ-A"]}}}, ["alpha", "beta"])
    with pytest.raises(ValueError, match="Duplicate"):
        split_sections("# A {#same}\n# B {#same}\n")
    with pytest.raises(ValueError, match="section limit"):
        split_sections("# Heading\n" * 4001)


def test_memory_distinguishes_evidence_linked_results_from_lessons():
    memory = [{"id": "run:task", "kind": "verified-result", "content": "Check passed",
               "evidence": "checks/1.json", "project": "private-path"},
              {"id": "lesson", "kind": "approved-learning", "content": "Review", "evidence": "review.json"}]
    root = ET.fromstring(worker_xml({"id": "alpha"}, {"spec": "spec", "memory": memory}))
    first, second = root.findall("memory/item")
    assert first.get("fact") == "true" and first.get("status") == "evidence-linked"
    assert second.get("fact") == "false"
    assert "private-path" not in ET.tostring(root, encoding="unicode")


def test_dispatch_rejects_modified_knowledge_artifact(tmp_path):
    plan = {"spec": SPEC, "spec_routing": ROUTING, "tasks": [{"id": "alpha"}, {"id": "beta"}]}
    (tmp_path / "specification.md").write_bytes(SPEC.encode())
    (tmp_path / "knowledge.xml").write_bytes(knowledge_xml(SPEC, "specification", ROUTING,
                                                           ["alpha", "beta"]).encode())
    verify_scoped_artifacts(tmp_path, plan)
    (tmp_path / "knowledge.xml").write_bytes(b"modified")
    with pytest.raises(ValueError, match="knowledge.xml changed"):
        verify_scoped_artifacts(tmp_path, plan)
