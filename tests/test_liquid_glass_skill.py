from pathlib import Path
import json

from vanguard.agents import make_plan
from vanguard.capabilities import build_catalog


ROOT = Path(__file__).resolve().parents[1]


def test_liquid_glass_skill_is_available_in_checkout_and_package():
    checkout = ROOT / ".agents/skills"
    packaged = ROOT / "src/vanguard/assets/skills"
    for root in (checkout, packaged):
        assert "liquid-glass-design" in {item["name"] for item in build_catalog(root)["skills"]}
    assert (checkout / "liquid-glass-design/SKILL.md").read_bytes() == (
        packaged / "liquid-glass-design/SKILL.md"
    ).read_bytes()


def test_planner_explains_when_to_use_liquid_glass():
    class Planner:
        def complete(self, messages):
            assert "liquid-glass-design for explicitly requested Liquid Glass" in messages[0]["content"]
            return {"content": json.dumps({
                "version": 1, "name": "Glass UI", "spec": "A glass command bar.",
                "tasks": [{"id": "ui", "title": "Build command bar", "prompt": "Implement it.",
                           "paths": ["src/"], "skills": ["liquid-glass-design"],
                           "classification": {"intent": "implement", "domain": "product",
                                              "rationale": "Requested glass UI.", "confidence": 0.9,
                                              "tools": [], "unavailable": []}, "checks": [["verify"]]}],
                "integration_checks": [["verify"]],
            })}, {}

    plan = make_plan(Planner(), "Build a Liquid Glass command bar", skills_root=ROOT / ".agents/skills")
    assert plan["tasks"][0]["skills"] == ["liquid-glass-design"]
