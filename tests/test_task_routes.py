import json

import pytest

from vanguard.agents import LocalWorker


@pytest.mark.parametrize(("selected", "allowed"), [(False, False), (True, True), (None, True)])
def test_worker_applies_route_to_advertised_and_requested_tools(tmp_path, monkeypatch, selected, allowed):
    name = "modern_web_guidance"
    skill = tmp_path / "modern-web-guidance"
    skill.mkdir()
    (skill / "SKILL.md").write_text("---\nname: modern-web-guidance\ndescription: Test guide\n---\n")
    task = {"id": "web", "skills": ["modern-web-guidance"], "paths": ["page.html"], "checks": []}
    if selected is not None:
        task["classification"] = {"intent": "implement", "domain": "web", "rationale": "Update UI",
                                  "confidence": 0.9, "tools": [name] if selected else [], "unavailable": []}
    calls = []

    def guide(*args):
        calls.append(args)
        return {"guide": "test fixture"}

    monkeypatch.setattr("vanguard.web_guidance.modern_web_guidance", guide)

    class Client:
        model = "route-test"

        def complete(self, messages, tools):
            if messages[-1]["role"] == "tool":
                return {"role": "assistant", "content": "Done"}, {}
            self.exposed = {tool["function"]["name"] for tool in tools}
            return {"role": "assistant", "tool_calls": [{"id": "guide", "function": {
                "name": name, "arguments": '{"action":"search","query":"html forms"}'}}]}, {}

    client = Client()
    LocalWorker(client)(task, tmp_path, {"spec": "Update UI", "run_dir": str(tmp_path),
                                         "skills_root": tmp_path, "timeout": 3})
    assert bool(calls) is allowed
    assert (name in client.exposed) is allowed
    assert "read_file" in client.exposed
    trace = json.loads((tmp_path / "evidence/agent-web-1.json").read_text())
    assert [(event["tool"], event["error"]) for event in trace["tools"]] == [(name, not allowed)]
