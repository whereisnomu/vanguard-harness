import json

import pytest

from vanguard.agents import make_plan
from vanguard.contracts import ContractError


@pytest.fixture
def planned_task():
    return {
        "id": "inspect-ui",
        "title": "Inspect the UI",
        "prompt": "Check dialog behavior",
        "paths": ["tests/"],
        "checks": [["verify"]],
        "skills": ["modern-web-guidance"],
    }


class Planner:
    def __init__(self, task):
        self.task = task
        self.requests = []

    def complete(self, messages):
        self.requests.append(messages)
        return {"content": json.dumps({
            "version": 1,
            "name": "Dialog review",
            "spec": "Check dialog behavior.",
            "tasks": [self.task],
            "integration_checks": [["verify"]],
        })}, {}


def test_planner_rejects_task_without_classification(planned_task):
    with pytest.raises(ContractError, match=r"inspect-ui.*classification"):
        make_plan(Planner(planned_task), "Check dialog behavior")


@pytest.fixture
def classified_task(planned_task):
    planned_task["classification"] = {
        "intent": "review",
        "domain": "web",
        "rationale": "Check dialog behavior against web standards.",
        "confidence": 0.9,
        "tools": ["modern_web_guidance"],
        "unavailable": [],
    }
    return planned_task


@pytest.fixture
def skills_root(tmp_path):
    skill_dir = tmp_path / "skills" / "modern-web-guidance"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: modern-web-guidance\ndescription: Check browser standards.\n---\n"
        "Skill instructions stay out of the catalog.\n", encoding="utf-8",
    )
    return skill_dir.parent


def test_planner_sends_catalog_and_worker_backend_in_one_call(classified_task, skills_root):
    planner = Planner(classified_task)

    plan = make_plan(planner, "Check dialog behavior", ["app.html"],
                     worker_backend="local", skills_root=skills_root)

    assert len(planner.requests) == 1
    inputs = json.loads(planner.requests[0][1]["content"])
    assert inputs["project_files"] == ["app.html"]
    assert inputs["worker_backend"] == "local"
    catalog = inputs["capability_catalog"]
    assert catalog["skills"] == [
        {"name": "modern-web-guidance", "description": "Check browser standards."},
    ]
    assert [(tool["name"], tool["backends"], tool["required_skills"]) for tool in catalog["tools"]
            if tool["name"] == "modern_web_guidance"] == [
        ("modern_web_guidance", ["local"], ["modern-web-guidance"]),
    ]
    assert plan["tasks"] == [classified_task]


@pytest.mark.parametrize(("backend", "skills", "route_changes", "detail"), [
    ("hermes", ["modern-web-guidance"], {}, r"modern_web_guidance.*hermes"),
    ("local", [], {}, r"modern_web_guidance.*modern-web-guidance"),
    ("local", ["missing-skill"], {}, "missing-skill"),
    ("local", [], {"tools": ["missing_tool"]}, "missing_tool"),
    ("local", [], {"tools": ["save_progress"]}, "save_progress"),
    ("local", [], {"tools": [], "unavailable": ["tool:required_tool"]}, "tool:required_tool"),
    ("local", ["modern-web-guidance"], {"confidence": float("nan")}, "confidence"),
])
def test_planner_rejects_impossible_or_invalid_routes(
    classified_task, skills_root, backend, skills, route_changes, detail,
):
    classified_task["skills"] = skills
    classified_task["classification"].update(route_changes)

    with pytest.raises(ContractError, match=rf"inspect-ui.*{detail}"):
        make_plan(Planner(classified_task), "Check dialog behavior",
                  worker_backend=backend, skills_root=skills_root)
