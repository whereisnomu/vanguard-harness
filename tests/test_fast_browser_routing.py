import json

from vanguard.agents import HermesWorker, make_plan


def test_planner_prompt_limits_fast_browser_to_running_local_ui_on_codex():
    class Planner:
        def complete(self, messages):
            rules = messages[0]["content"]
            assert (
                "Assign vanguard-fast-browser only to Codex worker tasks that need to inspect or "
                "interact with a running local web UI."
            ) in rules
            assert "Leave it off static web edits" in rules
            return {"content": json.dumps({
                "version": 1, "name": "Verify UI", "spec": "Verify the running local UI",
                "tasks": [{"id": "qa", "title": "Verify UI", "prompt": "Inspect localhost",
                           "paths": ["tests/"], "skills": ["vanguard-fast-browser"],
                           "checks": [["check"]], "classification": {
                               "intent": "verify", "domain": "web", "rationale": "Inspect the running UI",
                               "confidence": 1, "tools": [], "unavailable": [],
                           }}],
                "integration_checks": [["check"]],
            })}, {}

    plan = make_plan(Planner(), "Verify the running local UI using Codex", worker_backend="codex")
    assert plan["tasks"][0]["skills"] == ["vanguard-fast-browser"]


def test_hermes_does_not_register_browser_even_if_skill_is_selected(tmp_path, monkeypatch):
    import vanguard.agents as agents

    def fake_run(argv, cwd, timeout, env=None, input_text=None):
        assert not any("mcp_servers." in arg or "server.cjs" in arg for arg in argv)
        return {"code": 0, "output": "", "seconds": 0}

    monkeypatch.setattr(agents, "run", fake_run)
    (tmp_path / "evidence").mkdir()
    HermesWorker("hermes", tmp_path)(
        {"id": "qa", "prompt": "Inspect localhost", "paths": [], "checks": [],
         "skills": ["vanguard-fast-browser"]},
        tmp_path, {"run_dir": tmp_path, "spec": "Local QA"},
    )
