import json

from vanguard.desktop import research_resume_prompt


def test_research_resume_prompt_uses_saved_checkpoint_not_chat_history(tmp_path):
    workspace = tmp_path / "research" / "agent-lifecycle"
    workspace.mkdir(parents=True)
    (workspace / "state.json").write_text(json.dumps({
        "question": "How should the agent resume long work?",
        "phase": "searching",
        "done": ["Reviewed Anthropic long-running agent report"],
        "open_questions": ["How often should Qwen checkpoint?"],
        "next_action": "Find and screen primary research on context retrieval.",
    }), encoding="utf-8")

    prompt = research_resume_prompt(workspace)

    assert "How should the agent resume long work?" in prompt
    assert str(workspace) in prompt
    assert "Reviewed Anthropic long-running agent report" in prompt
    assert "Find and screen primary research on context retrieval." in prompt
    assert "How often should Qwen checkpoint?" in prompt
    assert "chat history" not in prompt.lower()
