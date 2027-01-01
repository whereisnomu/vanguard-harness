"""Select bundled agent guidance for configured quality gates."""

from copy import deepcopy
from importlib.resources import files
from pathlib import Path
from xml.etree import ElementTree as ET

from .xml_safety import parse_xml


def _reference():
    bundled = files("vanguard").joinpath("assets/quality-gates.xml")
    if bundled.is_file():
        return parse_xml(bundled.read_bytes())
    # Editable source checkout. Wheels contain the same document as an asset.
    checkout = Path(__file__).resolve().parents[2]
    if (checkout / "pyproject.toml").is_file():
        return parse_xml((checkout / "docs/QUALITY-GATES.xml").read_bytes())
    raise ValueError("Bundled quality-gates guidance is missing")


def quality_guidance(settings):
    """Return a scoped XML element, or no guidance when gates are disabled."""
    if not settings or not settings.get("enabled"):
        return None
    reference = _reference()
    if reference.tag != "quality_gates" or reference.get("version") != "1":
        raise ValueError("Invalid quality-gates guidance")
    profiles = settings.get("profiles", ["auto"])
    root = ET.Element("quality_gate_guidance", {"version": "1", "mode": settings.get("mode", "new")})
    for tag in ("purpose", "scope", "workflow", "diagnostics", "profiles", "architecture", "licenses",
                "custom_checks", "manual_check", "evidence"):
        if tag in ("architecture", "licenses") and not settings.get(tag):
            continue
        section = reference.find(tag)
        if section is None:
            raise ValueError(f"Missing quality-gates guidance section: {tag}")
        section = deepcopy(section)
        if tag == "profiles" and "auto" not in profiles:
            for profile in list(section):
                if profile.get("name") not in profiles:
                    section.remove(profile)
        root.append(section)
    return root
