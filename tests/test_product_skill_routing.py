import json

from vanguard.agents import make_plan


def test_planner_routes_ui_and_product_skills_only_to_relevant_tasks():
    class Planner:
        def complete(self, messages):
            rules = messages[0]["content"]
            assert "product-design-and-ux for task flows" in rules
            assert "frontend-design when implementing or reshaping a user interface" in rules
            assert "web-accessibility for web semantics" in rules
            assert "Assign at most two of these product/design skills to one task" in rules
            return {"content": json.dumps({
                "version": 1,
                "name": "Chat interface",
                "spec": "Users can submit requests in a persistent chat view.",
                "tasks": [{
                    "id": "chat-ui",
                    "title": "Build the chat view",
                    "prompt": "Implement the approved conversation flow.",
                    "paths": ["src/", "tests/"],
                    "skills": ["product-design-and-ux", "frontend-design"],
                    "classification": {
                        "intent": "implement", "domain": "product",
                        "rationale": "Implement the approved chat flow.", "confidence": 0.9,
                        "tools": [], "unavailable": [],
                    },
                    "checks": [["verify"]],
                }],
                "integration_checks": [["verify"]],
            })}, {}

    plan = make_plan(Planner(), "Make the existing product flow feel like a chat.")

    assert plan["tasks"][0]["skills"] == ["product-design-and-ux", "frontend-design"]
