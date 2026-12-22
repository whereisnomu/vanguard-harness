import json

import pytest

import vanguard.web_guidance as web_guidance
from vanguard.agents import LocalWorker, messages_for, tools_for, worker_environment
from vanguard.sessions import Session


def test_search_uses_pinned_cli_and_disables_query_telemetry(tmp_path, monkeypatch):
    harness = tmp_path / "harness"
    skills_root = harness / ".agents" / "skills"
    skills_root.mkdir(parents=True)
    calls = []

    def fake_run(argv, cwd, timeout, env=None, input_text=None, inherit_env=True):
        calls.append((argv, cwd, timeout, env, input_text, inherit_env))
        return {"code": 0, "output": '[{"id":"dialog","description":"Accessible dialog"}]'}

    monkeypatch.setattr(web_guidance.shutil, "which", lambda _name: "C:/nodejs/npx.cmd")
    monkeypatch.setattr(web_guidance, "run", fake_run)

    result = web_guidance.modern_web_guidance("search", "accessible modal dialog", skills_root)

    argv, cwd, timeout, env, stdin, inherit_env = calls[0]
    assert argv == ["C:/nodejs/npx.cmd", "--yes", "modern-web-guidance@1.0.2", "search",
                    "accessible modal dialog", "--skill-version", web_guidance.SKILL_VERSION]
    assert cwd == harness
    assert timeout == 120
    assert env["DISABLE_TELEMETRY"] == "1"
    assert env["NPM_CONFIG_CACHE"] == str(harness / ".tools" / "npm-cache")
    assert env["NPM_CONFIG_USERCONFIG"] == str(harness / ".tools" / "npmrc")
    assert env["NPM_CONFIG_GLOBALCONFIG"] == str(harness / ".tools" / "npm-globalrc")
    assert inherit_env is False
    assert stdin is None
    assert "dialog" in result["output"]


def test_retrieve_loads_complete_cli_temp_file_within_size_limit(tmp_path, monkeypatch):
    harness = tmp_path / "harness"
    skills_root = harness / ".agents" / "skills"
    skills_root.mkdir(parents=True)
    temp = tmp_path / "temp"
    temp.mkdir()
    guide = temp / "mwg-guide-test.md"
    guide.write_text("# Dialog\nUse native dialog semantics and restore focus.", encoding="utf-8")
    monkeypatch.setattr(web_guidance.tempfile, "gettempdir", lambda: str(temp))
    monkeypatch.setattr(web_guidance.shutil, "which", lambda _name: "npx")
    monkeypatch.setattr(web_guidance, "run", lambda *args, **kwargs: {
        "code": 0,
        "output": (f"Output (12.6 KB, 2 lines) saved to {guide} to prevent CLI stdout truncation.\n"
                    f"Read {guide} in full using your file-reading tool."),
    })

    result = web_guidance.modern_web_guidance("retrieve", "dialog", skills_root)

    assert result["output"] == "# Dialog\nUse native dialog semantics and restore focus."


def test_rejects_invalid_actions_and_unbounded_ids(tmp_path):
    skills_root = tmp_path / ".agents" / "skills"
    skills_root.mkdir(parents=True)
    with pytest.raises(ValueError, match="action"):
        web_guidance.modern_web_guidance("legacy-scan", ".", skills_root)
    with pytest.raises(ValueError, match="guide IDs"):
        web_guidance.modern_web_guidance("retrieve", ",".join(["dialog"] * 6), skills_root)
    with pytest.raises(ValueError, match="2–5 word"):
        web_guidance.modern_web_guidance("search", "dialog", skills_root)


def test_retrieve_refuses_cli_temp_path_outside_system_temp(tmp_path, monkeypatch):
    skills_root = tmp_path / ".agents" / "skills"
    skills_root.mkdir(parents=True)
    temp = tmp_path / "temp"
    temp.mkdir()
    external = tmp_path / "mwg-guide-outside.md"
    external.write_text("untrusted", encoding="utf-8")
    monkeypatch.setattr(web_guidance.tempfile, "gettempdir", lambda: str(temp))
    monkeypatch.setattr(web_guidance.shutil, "which", lambda _name: "npx")
    monkeypatch.setattr(web_guidance, "run", lambda *args, **kwargs: {
        "code": 0, "output": f"Output (1 KB, 1 lines) saved to {external} to prevent CLI stdout truncation."
    })

    with pytest.raises(RuntimeError, match="safe temporary-file limit"):
        web_guidance.modern_web_guidance("retrieve", "dialog", skills_root)


def test_guidance_tool_is_scoped_to_tasks_that_select_the_skill():
    regular = {"id": "api", "skills": []}
    web = {"id": "ui", "skills": ["modern-web-guidance"]}

    assert all(item["function"]["name"] != "modern_web_guidance" for item in tools_for(regular))
    assert any(item["function"]["name"] == "modern_web_guidance" for item in tools_for(web))
    with pytest.raises(ValueError, match="not selected"):
        LocalWorker(None).dispatch("modern_web_guidance", {"action": "search", "query": "popover"},
                                   regular, None, {})


def test_guidance_cli_failure_is_returned_as_a_tool_error(tmp_path, monkeypatch):
    import vanguard.web_guidance as adapter

    def fail(*_args):
        raise RuntimeError("Modern Web Guidance search failed (exit 1)")

    monkeypatch.setattr(adapter, "modern_web_guidance", fail)
    task = {"skills": ["modern-web-guidance"]}
    with pytest.raises(ValueError, match="search failed"):
        LocalWorker(None).dispatch("modern_web_guidance", {"action": "search", "query": "modal dialog"},
                                   task, tmp_path, {"skills_root": tmp_path / ".agents" / "skills"})


def test_shell_workers_disable_guidance_telemetry_only_for_selected_web_tasks(tmp_path):
    skills_root = tmp_path / ".agents" / "skills"
    skills_root.mkdir(parents=True)
    assert worker_environment({"skills": []}, {"skills_root": skills_root}, tmp_path) is None
    env = worker_environment({"skills": ["modern-web-guidance"]}, {"skills_root": skills_root}, tmp_path)
    assert env["DISABLE_TELEMETRY"] == "1"
    assert env["NPM_CONFIG_CACHE"] == str(tmp_path / ".tools" / "npm-cache")


def test_selected_guidance_skill_is_loaded_into_local_worker_prompt(tmp_path):
    skills_root = tmp_path / ".agents" / "skills"
    skill = skills_root / "modern-web-guidance"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("Use modern_web_guidance before browser UI work.", encoding="utf-8")
    task = {"id": "dialog", "role": "implementer", "title": "Dialog", "prompt": "Build dialog",
            "paths": ["src/dialog.js"], "checks": [], "skills": ["modern-web-guidance"]}

    messages = messages_for(task, tmp_path, {"spec": "Build an accessible dialog", "skills_root": skills_root})

    assert "Use modern_web_guidance before browser UI work." in "\n".join(m["content"] for m in messages)


def test_planner_routes_browser_tasks_to_the_guidance_skill():
    from vanguard.agents import make_plan

    class Planner:
        def complete(self, messages, tools=None):
            self.messages = messages
            return {"content": json.dumps({"version": 1, "name": "Dialog", "spec": "Build a dialog",
                "tasks": [{"id": "dialog", "title": "Accessible dialog", "prompt": "Build dialog",
                           "paths": ["src/dialog.js"], "skills": ["modern-web-guidance"],
                           "classification": {"intent": "implement", "domain": "web",
                                              "rationale": "Build an accessible dialog", "confidence": 0.9,
                                              "tools": ["modern_web_guidance"], "unavailable": []},
                           "checks": [["python", "-m", "pytest"]]}],
                "integration_checks": [["python", "-m", "pytest"]]})}, {}

    planner = Planner()
    plan = make_plan(planner, "Build an accessible dialog UI", worker_backend="local")

    assert plan["tasks"][0]["skills"] == ["modern-web-guidance"]
    assert "Assign modern-web-guidance to tasks that modify HTML, CSS, DOM, or browser-side JavaScript" \
        in planner.messages[0]["content"]


def test_local_worker_sends_guidance_schema_only_when_skill_is_selected(tmp_path):
    skills_root = tmp_path / ".agents" / "skills"
    skill = skills_root / "modern-web-guidance"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("search web guidance", encoding="utf-8")

    class Client:
        model = "fixture"
        max_tokens = 3072

        def complete(self, messages, tools=None):
            self.schemas = tools
            return {"role": "assistant", "content": "Finished"}, {}

    client = Client()
    task = {"id": "ui", "role": "implementer", "title": "UI", "prompt": "Build UI",
            "paths": ["src/ui.js"], "checks": [], "skills": ["modern-web-guidance"]}

    LocalWorker(client)(task, tmp_path, {"spec": "Build UI", "run_dir": str(tmp_path),
                                         "skills_root": skills_root})

    assert "modern_web_guidance" in [item["function"]["name"] for item in client.schemas]


def test_large_guide_result_is_not_silently_truncated_and_handoff_keeps_id(tmp_path):
    task = {"id": "ui", "title": "UI", "paths": ["src/ui.js"]}
    session = Session(task, tmp_path, {"spec": "Build UI", "run_dir": str(tmp_path)}, [])
    call = {"id": "call-1", "function": {"name": "modern_web_guidance",
            "arguments": json.dumps({"action": "retrieve", "query": "dialog"})}}
    session.start_tool(call)
    guide = {"action": "retrieve", "version": "1.0.2", "output": "guide text\n" * 2500}
    session.finish_tool(call, guide, args={"action": "retrieve", "query": "dialog"})

    tool_message = session.data["messages"][-1]["content"]
    assert len(tool_message) > 16000
    assert session.handoff()["recent_actions"][-1]["query"] == "dialog"
