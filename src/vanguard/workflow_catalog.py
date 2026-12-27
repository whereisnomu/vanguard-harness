"""Discover user-facing Vanguard workflows and their supported entry points."""


def workflow_catalog():
    """Return a fresh catalog. Availability of a skill or worker is checked by the client."""
    return {
        "orchestrator": {
            "skill": "vanguard-orchestrator",
            "tools": ["vanguard_prepare_task", "vanguard_run_task", "vanguard_task_status", "vanguard_resume_task"],
            "use": "Multi-step software work and durable task continuation.",
        },
        "build": {
            "skill": "vanguard-build",
            "tools": ["vanguard_build_prepare", "vanguard_run_task", "vanguard_task_status"],
            "use": "Explicit Vanguard build requests. Preparation does not start execution.",
        },
        "research": {
            "skill": "vanguard-research",
            "tools": ["vanguard_research_init", "vanguard_research_status", "vanguard_research_validate",
                      "vanguard_research_web"],
            "use": "Long-running source-grounded research with a project workspace.",
        },
        "ai-analyzer": {
            "skill": "vanguard-ai-analyzer",
            "tools": ["vanguard_analyze_project"],
            "use": "Read-only static project evidence and limitations.",
        },
        "documents": {
            "skill": "vanguard-document",
            "tools": ["vanguard_document_render"],
            "use": "Render a selected project JSON document to local files without fetching packages.",
        },
        "requirements": {
            "skill": "vanguard-intake",
            "tools": ["vanguard_formalize"],
            "use": "Formalize new requests first. Task preparation persists intake and enforces the requirements gate.",
        },
        "sessions": {
            "tools": ["vanguard_sessions_list", "vanguard_sessions_search", "vanguard_sessions_show",
                      "vanguard_sessions_handoff"],
            "use": "Find and preview authorized local session handoffs.",
        },
        "verification": {
            "tools": ["vanguard_diff_review", "vanguard_verify_citations", "vanguard_outcomes",
                      "vanguard_scorecard", "vanguard_release_status"],
            "use": "Inspect changes, citations, outcomes and release evidence.",
        },
        "monitoring": {
            "tools": ["vanguard_monitor_status", "vanguard_monitor_alerts", "vanguard_check_log"],
            "use": "Inspect saved run progress and warnings.",
        },
        "fast-browser": {
            "skill": "vanguard-fast-browser",
            "tools": [],
            "availability": "Opted-in Codex worker with browser_batch; not a general Vanguard MCP tool.",
            "use": "Verify a running loopback web application.",
        },
        "skills": {
            "tools": [],
            "cli": "vanguard skills list",
            "use": "Inspect installed skill metadata; installation remains an explicit action.",
        },
        "external-cli": {
            "tools": [],
            "cli": "vanguard anything search",
            "use": "Discover agent-native CLI packages. Installation requires an approved exact package.",
        },
        "learning": {
            "tools": [],
            "cli": "vanguard learn status",
            "use": "Inspect local learning evidence; proposals require human review.",
        },
    }
