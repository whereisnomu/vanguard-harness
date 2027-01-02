"""Versioned XML envelopes for Codex planning and task handoffs."""

import hashlib
import re
from xml.etree import ElementTree as ET


_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]*\Z")
_INVALID = re.compile(r"[^\x09\x0a\x0d\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def _text(value):
    value = str(value)
    if _INVALID.search(value):
        raise ValueError("Context contains characters forbidden in XML 1.0")
    return value


def _append(parent, name, value):
    name = _text(name)
    node = ET.SubElement(parent, name if _NAME.fullmatch(name) else "entry")
    if not _NAME.fullmatch(name):
        node.set("key", name)
    if isinstance(value, dict):
        if not value:
            node.set("type", "object")
        for key, item in value.items():
            _append(node, key, item)
    elif isinstance(value, (list, tuple)):
        node.set("type", "list")
        for item in value:
            _append(node, "item", item)
    elif value is None:
        node.set("type", "null")
    elif isinstance(value, bool):
        node.set("type", "boolean")
        node.text = "true" if value else "false"
    elif isinstance(value, (int, float)):
        node.set("type", "number")
        node.text = _text(value)
    else:
        node.text = _text(value)
    return node


def _root(stage, status="ready"):
    return ET.Element("vanguard_context", {"version": "1", "stage": stage, "status": status})


def _serialize(root):
    # XML parsers normalize literal CR characters. Character references preserve
    # the exact specification bytes used by the controller's SHA-256.
    return ET.tostring(root, encoding="unicode", short_empty_elements=True).replace("\r", "&#13;")


def _memory(root, items):
    """Expose evidence and provenance without sending project-local ledger metadata."""
    memory = ET.SubElement(root, "memory")
    for item in items:
        if not isinstance(item, dict) or not all(isinstance(item.get(k), str)
                                                  for k in ("id", "kind", "content", "evidence")):
            _append(memory, "item", item)
            continue
        kind = item["kind"]
        node = ET.SubElement(memory, "item", {"id": _text(item["id"]), "kind": _text(kind),
                             "fact": "true" if kind == "verified-result" and item["evidence"] else "false",
                             "status": "evidence-linked" if item["evidence"] else "unverified"})
        ET.SubElement(node, "content").text = _text(item["content"])
        if item["evidence"]:
            ET.SubElement(node, "evidence").text = _text(item["evidence"])


def specification_sha256(spec):
    """Validate XML-compatible specification text and hash its original bytes."""
    return hashlib.sha256(_text(spec).encode("utf-8")).hexdigest()


def intake_xml(decision):
    """Render a formalization decision, including unresolved questions."""
    root = _root("formalize", decision["status"])
    _intake_fields(root, decision)
    return _serialize(root)


def _intake_fields(root, decision):
    _append(root, "objective", decision["objective"])
    requirements = ET.SubElement(root, "requirements")
    confirmed = decision.get("confirmed_answers", {})
    for key, value in decision.get("requirements", {}).items():
        node = _append(requirements, key, value)
        node.set("source", "user-answer" if key in confirmed else "request")
    for key in ("answer_errors", "workflow"):
        _append(root, key, decision.get(key, {} if key != "workflow" else []))
    _append(root, "questions", decision.get("gaps", []))


def _append_intake(root, decision, *, include_workflow=True):
    node = ET.SubElement(root, "intake", {"status": _text(decision["status"])})
    if include_workflow:
        _intake_fields(node, decision)
    else:
        _append(node, "objective", decision["objective"])
        requirements = ET.SubElement(node, "requirements")
        for key, value in decision.get("requirements", {}).items():
            item = _append(requirements, key, value)
            item.set("source", "user-answer" if key in decision.get("confirmed_answers", {}) else "request")


def planner_xml(payload):
    """Render the controller's planner input without changing the plan contract."""
    root = _root("plan")
    for key, value in payload.items():
        if key == "confirmed_requirements" and "intake" in payload:
            continue
        if key == "intake":
            _append_intake(root, value)
            continue
        if key == "capability_catalog" and payload.get("worker_backend") == "codex" and "tools" in value:
            # The full controller catalog is retained for validation. Codex only
            # needs tool metadata for tools supported on its own route.
            value = {**value, "tools": [tool for tool in value["tools"]
                                       if "codex" in tool.get("backends", [])]}
        _append(root, key, value)
    return _serialize(root)


def worker_xml(task, context, *, project_rules=(), practices=(), controller_checks=None):
    """Render one assigned task and the context available to its worker."""
    return _worker_xml(task, context, project_rules=project_rules, practices=practices,
                       controller_checks=controller_checks)


def ticket_xml(task, context, spec_sha256):
    """Render a stored ticket referencing the controller's shared specification."""
    if not re.fullmatch(r"[0-9a-f]{64}", spec_sha256):
        raise ValueError("Invalid specification SHA-256")
    return _worker_xml(task, context, spec_reference=spec_sha256)


def _worker_xml(task, context, *, project_rules=(), practices=(), controller_checks=None, spec_reference=None):
    root = _root("implement")
    if spec_reference is None and context.get("spec_routing") is not None:
        from .knowledge import select_sections

        if not context.get("spec_path"):
            raise ValueError("Scoped specification requires an addressable full specification")
        spec = context["spec"]
        node = ET.SubElement(root, "specification", {"sha256": specification_sha256(spec),
                             "href": _text(context["spec_path"]), "scoped": "true"})
        for section in select_sections(spec, context["spec_routing"], task["id"], context["task_ids"]):
            part = ET.SubElement(node, "section", {"id": section["id"], "fact": "false", "status": "spec"})
            part.text = section["text"]
    elif spec_reference is None:
        spec = context["spec"]
        node = _append(root, "specification", spec)
        node.set("sha256", specification_sha256(spec))
    else:
        root.set("version", "2")
        ET.SubElement(root, "specification", {"sha256": spec_reference, "href": "../specification.md"})
    if context.get("goal") is not None:
        _append(root, "goal", context["goal"])
    if context.get("intake"):
        _append_intake(root, context["intake"], include_workflow=False)
    _append(root, "task", task)
    if context.get("worktree"):
        _append(root, "worktree", context["worktree"])
    if controller_checks is not None:
        _append(root, "controller_checks", controller_checks)
    if project_rules:
        _append(root, "project_instructions", project_rules)
    if practices:
        _append(root, "practices", practices)
        from .practices import append_practices

        append_practices(root, [item["name"] for item in practices])
    if context.get("quality_gate_guidance") is not None:
        root.append(context["quality_gate_guidance"])
    if context.get("knowledge_context"):
        node = ET.SubElement(root, "knowledge_context", {"fact": "false", "status": "inferred"})
        node.text = _text(context["knowledge_context"])
    for key in ("memory", "handoff", "verification_feedback"):
        if context.get(key):
            if key == "memory" and isinstance(context[key], (list, tuple)):
                _memory(root, context[key])
            else:
                _append(root, key, context[key])
    return _serialize(root)
