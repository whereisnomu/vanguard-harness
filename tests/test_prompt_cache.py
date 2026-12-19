"""Prompt-prefix stability and cache accounting for the local worker."""
import copy
import json

from vanguard.agents import LocalWorker, messages_for
from vanguard.cli import usage_report


def test_system_prompt_is_identical_across_tasks_with_different_skills(tmp_path):
    skills = tmp_path / "skills"
    (skills / "modern-web-guidance").mkdir(parents=True)
    (skills / "modern-web-guidance" / "SKILL.md").write_text("Guidance text", encoding="utf-8")
    plain = {"id": "api", "title": "API", "prompt": "Add endpoint", "paths": ["src/api.py"],
             "checks": [], "skills": []}
    web = {"id": "ui", "title": "UI", "prompt": "Add dialog", "paths": ["src/ui.js"],
           "checks": [], "skills": ["modern-web-guidance"]}
    context = {"spec": "Shared spec", "goal": {"objective": "Ship"},
               "memory": [{"text": "fact"}], "skills_root": skills}

    first = messages_for(plain, tmp_path, context)
    second = messages_for(web, tmp_path, context)

    assert first[0] == second[0]
    shared = first[1]["content"].split('"task":', 1)[0]
    assert second[1]["content"].startswith(shared)
    assert "Guidance text" in second[1]["content"]
    assert "Guidance text" not in first[1]["content"]


def test_local_worker_resends_identical_message_prefix_on_every_turn(tmp_path):
    seen = []

    class Client:
        model, max_tokens = "fixture", 100

        def complete(self, messages, tools=None):
            seen.append(copy.deepcopy(messages))
            if len(seen) == 1:
                return {"role": "assistant", "tool_calls": [{"id": "one", "function": {
                    "name": "write_file",
                    "arguments": json.dumps({"path": "out.txt", "content": "ok"})}}]}, {}
            return {"role": "assistant", "content": "Done"}, {}

    result = LocalWorker(Client(), max_turns=5, max_sessions=1)(
        {"id": "t", "title": "T", "prompt": "Write out.txt", "paths": ["out.txt"], "checks": []},
        tmp_path, {"spec": "Write out.txt", "run_dir": tmp_path, "timeout": 10})

    assert result["summary"] == "Done"
    assert len(seen) == 2
    assert seen[1][:len(seen[0])] == seen[0]


def test_chat_client_sends_prompt_cache_fields_only_when_configured():
    from vanguard.agents import ChatClient

    sent = []

    def fake_request(path, value=None):
        sent.append(value)
        return {"choices": [{"message": {"role": "assistant", "content": "ok"}}]}

    plain = ChatClient(model="fixture")
    plain.request = fake_request
    plain.complete([{"role": "user", "content": "hi"}])
    assert "prompt_cache_key" not in sent[-1]
    assert "prompt_cache_retention" not in sent[-1]

    cached = ChatClient(model="fixture", prompt_cache_key="project", prompt_cache_retention="24h")
    cached.request = fake_request
    cached.complete([{"role": "user", "content": "hi"}])
    assert sent[-1]["prompt_cache_key"] == "project"
    assert sent[-1]["prompt_cache_retention"] == "24h"


def test_usage_report_measures_cached_api_input_tokens(tmp_path):
    run = tmp_path / "run"
    evidence = run / "evidence"
    evidence.mkdir(parents=True)
    (run / "state.json").write_text(json.dumps({"status": "complete", "tasks": {"edit": {
        "status": "merged", "worker": {"backend": "local", "model": "fixture", "seconds": 1.0}}}}),
        encoding="utf-8")
    (evidence / "agent-edit-1.json").write_text(json.dumps({"usage_by_call": [
        {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110,
         "prompt_tokens_details": {"cached_tokens": 80}},
        {"prompt_tokens": 50, "completion_tokens": 5, "total_tokens": 55},
    ]}), encoding="utf-8")

    report = usage_report(run)

    assert report["api_cache"] == {"measured_calls": 1, "prompt_tokens": 100,
                                   "cached_tokens": 80, "hit_ratio": 0.8}
    assert report["tokens_reported_by_api"] == {"prompt_tokens": 150, "completion_tokens": 15,
                                                "total_tokens": 165}
