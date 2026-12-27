import json
import tomllib
from pathlib import Path

from vanguard.agents import make_plan
from vanguard.agents import messages_for


def test_researcher_tasks_receive_the_durable_research_skill_automatically(tmp_path):
    skills = tmp_path / "skills"
    skill = skills / "vanguard-research"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("Record findings and checkpoint state automatically.", encoding="utf-8")
    task = {"id": "compare-models", "role": "researcher", "title": "Compare models",
            "prompt": "Find supported claims", "paths": ["research/study/notes/compare-models.md"],
            "checks": [], "skills": []}

    messages = messages_for(task, tmp_path / "worktree", {"spec": "Research project", "skills_root": skills})

    assert "Record findings and checkpoint state automatically." in "\n".join(m["content"] for m in messages)
    assert '"vanguard-research"' in messages[1]["content"]


def test_nonresearcher_tasks_do_not_load_the_research_skill(tmp_path):
    skills = tmp_path / "skills"
    skill = skills / "vanguard-research"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("Research-only instructions.", encoding="utf-8")
    task = {"id": "change-ui", "role": "implementer", "title": "Change UI",
            "prompt": "Update the button", "paths": ["app.py"], "checks": [], "skills": []}

    messages = messages_for(task, tmp_path / "worktree", {"spec": "Coding task", "skills_root": skills})

    assert "Research-only instructions." not in "\n".join(m["content"] for m in messages)


def test_planner_knows_to_assign_research_tasks_the_researcher_role():
    class Planner:
        def complete(self, messages, tools=None):
            self.messages = messages
            return {"content": json.dumps({"version": 1, "name": "Evidence study", "spec": "Trace claims to sources",
                "tasks": [{"id": "collect-evidence", "title": "Collect evidence", "role": "researcher",
                           "prompt": "Investigate the subquestion", "paths": ["research/study/notes/evidence.md"],
                           "classification": {
                               "intent": "research", "domain": "citations",
                               "rationale": "Trace claims to sources.", "confidence": 0.9,
                               "tools": [], "unavailable": [],
                           },
                           "checks": [["python", "-c", "print('ok')"]]}],
                "integration_checks": [["python", "-c", "print('ok')"]]})}, {}

    planner = Planner()
    plan = make_plan(planner, "Research whether this workflow preserves citations")

    assert plan["tasks"][0]["role"] == "researcher"
    assert "automatically receive the durable vanguard-research skill" in planner.messages[0]["content"]


def test_meta_api_is_not_a_runtime_profile():
    config = Path(__file__).resolve().parents[1] / "harness.toml"
    settings = tomllib.loads(config.read_text(encoding="utf-8"))

    assert "meta" not in settings["profiles"]
    assert settings["default_profile"] == "openai_compatible"
    assert settings.get("roles", {}).get("planner", settings["default_profile"]) == "openai_compatible"
    assert "codex" in settings["profiles"]


def test_luna_profiles_use_explicit_models_with_the_documented_default():
    config = Path(__file__).resolve().parents[1] / "harness.toml"
    settings = tomllib.loads(config.read_text(encoding="utf-8"))

    assert settings["default_profile"] == "openai_compatible"
    assert settings["profiles"]["codex_luna_max"]["backend"] == "codex"
    assert settings["profiles"]["codex_luna_max"]["model"] == "gpt-6-luna"
    assert settings["profiles"]["codex_luna_max"]["reasoning_effort"] == "max"
    assert settings["profiles"]["codex_luna_max"]["worker_timeout"] == 1800
    assert settings["continuation"]["max_sessions"] == 12
    assert settings["profiles"]["codex_luna_max"]["verified_repair_attempts"] == 2
    assert settings["profiles"]["hermes_luna_5"] == {
        "backend": "hermes",
        "home": ".tools/hermes-home",
        "executable": ".tools/hermes-env/Scripts/hermes.exe",
        "provider": "bedrock",
        "model": "openai.gpt-5.6-luna",
        "worker_timeout": 900,
    }
    assert settings["profiles"]["hermes_luna_6"]["provider"] == "bedrock"
    assert settings["profiles"]["hermes_luna_6"]["model"] == "openai.gpt-6-luna"
    assert settings["profiles"]["hermes_luna_5_codex"]["provider"] == "openai-codex"
    assert settings["profiles"]["hermes_luna_5_codex"]["model"] == "gpt-5.6-luna"
    assert settings["profiles"]["hermes_luna_6_codex"]["provider"] == "openai-codex"
    assert settings["profiles"]["hermes_luna_6_codex"]["model"] == "gpt-6-luna"
