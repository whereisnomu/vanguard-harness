"""Render optional, product-specific UI handoff data as XML."""

from xml.etree import ElementTree as ET


_FIELDS = ("audience", "primary_task", "existing_patterns", "hierarchy", "states", "verification")


def ui_context_xml(context):
    """Render supported text fields without interpreting their contents as markup."""
    if not isinstance(context, dict):
        raise ValueError("ui_context must be an object")
    root = ET.Element("ui_context")
    for field in _FIELDS:
        if field not in context:
            continue
        value = context[field]
        node = ET.SubElement(root, field)
        if isinstance(value, str):
            node.text = value
        elif isinstance(value, list) and all(isinstance(item, str) for item in value):
            for item in value:
                ET.SubElement(node, "item").text = item
        else:
            raise ValueError(f"ui_context.{field} must be text or a list of text")
    return ET.tostring(root, encoding="unicode")
