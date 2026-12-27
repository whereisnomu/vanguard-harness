"""Addressable, lossless projections of specification sections for agent handoffs."""

import hashlib
import re
from pathlib import Path
from xml.etree import ElementTree as ET

from .xml_context import _serialize, _text

_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)[ \t]*(?:\r?\n)?$")
_FENCE = re.compile(r"^ {0,3}(\x60{3,}|~{3,})(.*)$")
_ANCHOR = re.compile(r"\s*\{#([A-Za-z][A-Za-z0-9_.-]{0,79})\}\s*$")
_ID = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,79}\Z")
_TASK_ID = re.compile(r"[a-z][a-z0-9-]{0,39}\Z")
MAX_SECTIONS = 4000


def split_sections(text):
    """Split ATX headings outside fences, preserving every original character."""
    _text(text)
    sections = []
    current = None
    used = set()
    fence = None
    for line in text.splitlines(keepends=True):
        marker = _FENCE.match(line.rstrip("\r\n"))
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = None
        elif marker:
            fence = marker[1]
        else:
            heading = _HEADING.match(line)
            if heading:
                title = re.sub(r"[ \t]+#+[ \t]*$", "", heading[2]).strip()
                anchor = _ANCHOR.search(title)
                if anchor:
                    title = title[:anchor.start()].strip()
                    key = anchor[1]
                    if key in used:
                        raise ValueError(f"Duplicate section ID: {key}")
                else:
                    base = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:65]
                    base = base if base and base[0].isalpha() else "section-" + hashlib.sha256(title.encode()).hexdigest()[:12]
                    key, suffix = base, 2
                    while key in used:
                        key, suffix = f"{base}-{suffix}", suffix + 1
                used.add(key)
                current = {"id": key, "title": title, "lines": []}
                sections.append(current)
                if len(sections) > MAX_SECTIONS:
                    raise ValueError("Knowledge exceeds section limit")
        if current is None:
            current = {"id": "preamble", "title": "Preamble", "lines": []}
            used.add("preamble")
            sections.append(current)
        current["lines"].append(line)
    for section in sections:
        section["text"] = "".join(section.pop("lines"))
    return sections


def validate_routing(text, routing, task_ids):
    """Validate opt-in section routing. Unlisted sections are always global."""
    sections = split_sections(text)
    ids = {s["id"] for s in sections}
    if any(not isinstance(t, str) or not _TASK_ID.fullmatch(t) for t in task_ids):
        raise ValueError("Invalid task ID")
    tasks = set(task_ids)
    if (not isinstance(routing, dict) or set(routing) != {"version", "sections"}
            or type(routing["version"]) is not int or routing["version"] != 1
            or not isinstance(routing["sections"], dict)):
        raise ValueError("Invalid specification routing schema")
    for key, value in routing["sections"].items():
        if key not in ids or not isinstance(value, dict) or set(value) - {"tasks", "depends_on"}:
            raise ValueError(f"Unknown section or routing fields: {key}")
        for field, allowed in (("tasks", tasks), ("depends_on", ids)):
            values = value.get(field, [])
            if (not isinstance(values, list) or (field == "tasks" and not values)
                    or any(not isinstance(v, str) or v not in allowed for v in values)
                    or len(values) != len(set(values))):
                raise ValueError(f"Invalid {field} for section {key}")
    remaining = {key: len(routing["sections"].get(key, {}).get("depends_on", [])) for key in ids}
    dependents = {key: [] for key in ids}
    for key, rule in routing["sections"].items():
        for dependency in rule.get("depends_on", []):
            dependents[dependency].append(key)
    ready = [key for key, count in remaining.items() if not count]
    while ready:
        for key in dependents[ready.pop()]:
            remaining[key] -= 1
            if not remaining[key]:
                ready.append(key)
    if any(remaining.values()):
        raise ValueError("Cyclic section dependency")
    return sections


def select_sections(text, routing, task_id, task_ids):
    sections = validate_routing(text, routing, task_ids)
    if task_id not in task_ids:
        raise ValueError("Unknown task for specification routing")
    rules = routing["sections"]
    scoped = {key for key, rule in rules.items() if task_id in rule["tasks"]}
    # An unassigned task receives the complete specification.
    if not scoped:
        return sections
    selected = scoped | {s["id"] for s in sections if s["id"] not in rules}
    pending = list(selected)
    while pending:
        for dependency in rules.get(pending.pop(), {}).get("depends_on", []):
            if dependency not in selected:
                selected.add(dependency)
                pending.append(dependency)
    return [s for s in sections if s["id"] in selected]


def knowledge_xml(text, document_id, routing=None, task_ids=()):
    """Render a deterministic XML index with lossless section text and provenance."""
    if not isinstance(document_id, str) or not _ID.fullmatch(document_id):
        raise ValueError("Invalid document ID")
    sections = validate_routing(text, routing, task_ids) if routing is not None else split_sections(text)
    root = ET.Element("knowledge", {"version": "1", "id": document_id,
                                    "kind": "specification" if routing is not None else "document",
                                    "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()})
    rules = routing["sections"] if routing is not None else {}
    for section in sections:
        key = section["id"]
        entry = ET.SubElement(root, "entry", {"id": key, "kind": "section",
                              "scope": "task" if key in rules else "global",
                              "fact": "false", "status": "spec" if routing is not None else "source"})
        ET.SubElement(entry, "title").text = section["title"]
        ET.SubElement(entry, "text").text = section["text"]
        for task in rules.get(key, {}).get("tasks", []):
            ET.SubElement(entry, "task", {"ref": task})
        for dependency in rules.get(key, {}).get("depends_on", []):
            ET.SubElement(entry, "depends", {"ref": dependency})
    content = _serialize(root)
    # Every exported document must also be accepted by the reader.
    from .xml_safety import parse_xml

    parse_xml(content.encode("utf-8"), max_bytes=4 * 1024 * 1024)
    return content


def read_knowledge(data):
    """Read canonical knowledge XML and verify its source hash and routing."""
    from .xml_safety import parse_xml

    root = parse_xml(data, max_bytes=4 * 1024 * 1024)
    if root.tag != "knowledge" or root.get("version") != "1":
        raise ValueError("Unsupported knowledge document")
    entries = root.findall("entry")
    text = "".join(entry.findtext("text") or "" for entry in entries)
    rules, task_ids = {}, set()
    for entry in entries:
        if entry.get("scope") == "task":
            tasks = [node.get("ref") for node in entry.findall("task")]
            dependencies = [node.get("ref") for node in entry.findall("depends")]
            rules[entry.get("id")] = {"tasks": tasks}
            if dependencies:
                rules[entry.get("id")]["depends_on"] = dependencies
            task_ids.update(tasks)
    routing = {"version": 1, "sections": rules}
    expected = knowledge_xml(text, root.get("id"),
                             routing if root.get("kind") == "specification" else None, task_ids)
    if _serialize(root) != expected:
        raise ValueError("Knowledge content, metadata or SHA-256 does not match the canonical source")
    return {"id": root.get("id"), "text": text, "routing": routing, "task_ids": sorted(task_ids),
            "sha256": root.get("sha256")}


def read_sections(document, section_ids):
    """Return only explicitly requested sections in source order."""
    if not section_ids or len(section_ids) != len(set(section_ids)):
        raise ValueError("Provide distinct section IDs")
    sections = split_sections(document["text"])
    requested = set(section_ids)
    if requested - {section["id"] for section in sections}:
        raise ValueError("Unknown knowledge section ID")
    return {"id": document["id"], "sha256": document["sha256"],
            "sections": [section for section in sections if section["id"] in requested]}


def index_sections(document):
    """List addressable headings without sending their content to the caller."""
    return {"id": document["id"], "sha256": document["sha256"],
            "sections": [{"id": section["id"], "title": section["title"]}
                         for section in split_sections(document["text"])]}


def verify_scoped_artifacts(directory, plan):
    """Check the persisted source and XML against the reviewed plan before dispatch."""
    directory = Path(directory)
    spec = plan["spec"].encode("utf-8")
    xml = knowledge_xml(plan["spec"], "specification", plan["spec_routing"],
                        [task["id"] for task in plan["tasks"]]).encode("utf-8")
    for name, expected in (("specification.md", spec), ("knowledge.xml", xml)):
        try:
            with (directory / name).open("rb") as stream:
                actual = stream.read(len(expected) + 1)
        except OSError as exc:
            raise ValueError(f"Scoped {name} is missing or unreadable; prepare a new run") from exc
        if actual != expected:
            raise ValueError(f"Scoped {name} changed; prepare a new run")
