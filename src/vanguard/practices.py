"""Compact, task-selected practice guidance for Codex XML handoffs."""

import re
from importlib.resources import files
from xml.etree import ElementTree as ET

from .xml_safety import parse_xml


def practice_entries(skills):
    """Return only entries for selected skills, in registry order."""
    root = parse_xml(files("vanguard").joinpath("agent_practices.xml").read_bytes())
    if root.tag != "practices" or root.attrib != {"version": "1"}:
        raise ValueError("Invalid practice registry")
    selected, seen, result = set(skills), set(), []
    for node in root:
        key, skill = node.get("id"), node.get("skill")
        if (node.tag != "practice" or set(node.attrib) != {"id", "skill"}
                or not key or not re.fullmatch(r"[a-z][a-z0-9-]*", key) or key in seen
                or not skill or not re.fullmatch(r"[a-z0-9-]+", skill)
                or [child.tag for child in node] != ["when", "action", "evidence"]
                or any(child.attrib or len(child) or not (child.text or "").strip() for child in node)):
            raise ValueError("Invalid practice registry entry")
        seen.add(key)
        if skill in selected:
            result.append({"id": key, "skill": skill, **{child.tag: child.text for child in node}})
    return result


def append_practices(parent, skills):
    entries = practice_entries(skills)
    if not entries:
        return
    registry = ET.SubElement(parent, "practice_guidance", {"version": "1"})
    for entry in entries:
        node = ET.SubElement(registry, "practice", {"id": entry["id"], "skill": entry["skill"]})
        for field in ("when", "action", "evidence"):
            ET.SubElement(node, field).text = entry[field]
