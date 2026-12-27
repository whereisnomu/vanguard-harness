"""Durable intake artifacts and conservative context budgets for Vanguard."""

import hashlib
import json
import re
from pathlib import Path

from .contracts import safe_relative
from .storage import save_json, write_bytes

CONTEXT_LIMIT = 120_000
POCOCK_SKILLS = (
    "domain-modeling", "grilling", "grill-with-docs", "to-spec", "to-tickets",
    "implement", "implement-spec", "tdd", "code-review",
)
STAGES = ("formalize", "grill-with-docs", "to-spec", "to-tickets", "implement", "implement-spec")
STAGE_SKILLS = {
    "formalize": [],
    "grill-with-docs": ["domain-modeling", "grilling"],
    "to-spec": ["to-spec"],
    "to-tickets": ["to-tickets"],
    "implement": ["implement", "tdd", "code-review"],
    "implement-spec": ["implement-spec"],
}


def context_limit(requested=None):
    """Keep local worker windows below the configured early rollover ceiling."""
    if requested is None:
        return CONTEXT_LIMIT
    if type(requested) is not int or requested < 2048:
        raise ValueError("context_tokens must be an integer >= 2048")
    return min(requested, CONTEXT_LIMIT)


def planning_request(repo, request):
    """Supply workflow instructions without uploading project document contents."""
    repo = Path(repo)
    references = [name for name in ("GLOSSARY.md", "docs/ARCHITECTURE.md") if (repo / name).is_file()]
    return (
        request + "\n\nVanguard planning procedure: formalize the current request first. "
        "Use domain-modeling and grilling to resolve material domain ambiguities against project "
        "documentation where the client has authorized access. Do not claim to have read unavailable files. "
        "Ask only when an answer is essential. Synthesize the specification, then "
        "decompose it into independently verifiable vertical tickets with dependencies. "
        "Each ticket gets a fresh worker session. Finish with specification-level verification. "
        "The user may skip reading the specification; preserve its acceptance criteria for verification."
        "\nAvailable local reference paths: " + ", ".join(references)
    )


def write_workflow(job, plan, requirements, plan_sha256):
    """Record the planned specification and isolated ticket handoffs."""
    from .xml_context import specification_sha256

    job = Path(job)
    spec = plan["spec"].encode("utf-8")
    spec_sha256 = specification_sha256(plan["spec"])
    tickets = []
    xml_tickets = {}
    for task in plan["tasks"]:
        # IDs are already checked by the plan contract. Validate again at the file boundary.
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", task["id"]):
            raise ValueError("Invalid ticket ID")
        for path in task["paths"]:
            safe_relative(path)
        relative = f"tickets/{task['id']}.json"
        save_json(job / relative, {
            "version": 1, "session": "fresh", "plan_sha256": plan_sha256,
            "spec_sha256": spec_sha256, "task": task,
        })
        tickets.append(relative)
        xml_relative, xml_bytes = _ticket_xml(plan, task, spec_sha256, version=2)
        write_bytes(job / xml_relative, xml_bytes)
        xml_tickets[xml_relative] = hashlib.sha256(xml_bytes).hexdigest()
    write_bytes(job / "specification.md", spec)
    knowledge_hash = None
    if plan.get("spec_routing") is not None:
        from .knowledge import knowledge_xml

        data = knowledge_xml(plan["spec"], "specification", plan["spec_routing"],
                             [task["id"] for task in plan["tasks"]]).encode("utf-8")
        write_bytes(job / "knowledge.xml", data)
        knowledge_hash = hashlib.sha256(data).hexdigest()
    save_json(job / "workflow.json", {
        "version": 1, "plan_sha256": plan_sha256, "spec_sha256": spec_sha256,
        "requirements": requirements["requirements"],
        "stages": [{"id": stage, "skills": STAGE_SKILLS[stage]} for stage in STAGES],
        "tickets": tickets, "context_limit_tokens": CONTEXT_LIMIT,
        "xml_context_version": 2, "xml_tickets": xml_tickets,
        **({"knowledge_sha256": knowledge_hash} if knowledge_hash else {}),
        "verification": "Run ticket checks and controller integration checks before completion.",
    })


def _ticket_xml(plan, task, spec_sha256, *, version):
    from .xml_context import ticket_xml, worker_xml

    context = {"spec": plan["spec"], "goal": plan.get("goal"), "intake": plan.get("intake")}
    if version == 1:
        xml = worker_xml(task, context)
    elif version == 2:
        xml = ticket_xml(task, context, spec_sha256)
    else:
        raise ValueError("Unsupported workflow XML version; prepare a new plan")
    return f"tickets/{task['id']}.xml", xml.encode("utf-8")


def verify_workflow(job, plan, plan_sha256):
    """Reject changed handoffs before executing a reviewed plan."""
    job = Path(job)
    spec = plan["spec"].encode("utf-8")
    spec_sha256 = hashlib.sha256(spec).hexdigest()
    try:
        workflow = json.loads((job / "workflow.json").read_text(encoding="utf-8"))
        xml_version = workflow.get("xml_context_version")
        if "xml_context_version" in workflow and xml_version not in (1, 2):
            raise ValueError("Unsupported workflow XML version; prepare a new plan")
        if ((job / "specification.md").read_bytes() != spec
                or workflow["plan_sha256"] != plan_sha256
                or workflow["spec_sha256"] != spec_sha256):
            raise ValueError("Workflow specification changed; prepare a new plan")
        if plan.get("spec_routing") is not None:
            from .knowledge import knowledge_xml

            data = knowledge_xml(plan["spec"], "specification", plan["spec_routing"],
                                 [task["id"] for task in plan["tasks"]]).encode("utf-8")
            if ((job / "knowledge.xml").read_bytes() != data
                    or workflow.get("knowledge_sha256") != hashlib.sha256(data).hexdigest()):
                raise ValueError("Workflow knowledge changed; prepare a new plan")
        expected = []
        xml_tickets = {}
        for task in plan["tasks"]:
            if not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", task["id"]):
                raise ValueError("Invalid ticket ID")
            relative = f"tickets/{task['id']}.json"
            expected.append(relative)
            ticket = json.loads((job / relative).read_text(encoding="utf-8"))
            if ticket != {"version": 1, "session": "fresh", "plan_sha256": plan_sha256,
                          "spec_sha256": spec_sha256, "task": task}:
                raise ValueError("Workflow ticket changed; prepare a new plan")
            if "xml_context_version" in workflow:
                xml_relative, xml_bytes = _ticket_xml(plan, task, spec_sha256, version=xml_version)
                if (job / xml_relative).read_bytes() != xml_bytes:
                    raise ValueError("Workflow XML ticket changed; prepare a new plan")
                xml_tickets[xml_relative] = hashlib.sha256(xml_bytes).hexdigest()
        if workflow["tickets"] != expected:
            raise ValueError("Workflow ticket list changed; prepare a new plan")
        if "xml_context_version" in workflow and (
                workflow.get("xml_tickets") != xml_tickets):
            raise ValueError("Workflow XML manifest changed; prepare a new plan")
    except (OSError, KeyError, json.JSONDecodeError) as error:
        raise ValueError("Workflow artifacts missing or invalid; prepare a new plan") from error
