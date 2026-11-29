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


def test_desktop_opens_with_hermes_even_with_a_legacy_codex_preference(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from vanguard.desktop import VanguardDesktop

    class StringVar:
        def __init__(self, value):
            self.value = value

        def get(self):
            return self.value

    class Window:
        def __getattr__(self, name):
            return lambda *args: None

    for name in ("_configure_styles", "_build", "refresh_chats", "refresh_research", "refresh_resume_label"):
        monkeypatch.setattr(VanguardDesktop, name, lambda self: None)
    local_state = tmp_path / ".vanguard" / "ui.json"
    local_state.parent.mkdir()
    local_state.write_text('{"backend": "codex"}', encoding="utf-8")
    cfg = {"profiles": {"hermes": {"backend": "hermes"}, "codex": {"backend": "codex"}}}
    ui = VanguardDesktop(SimpleNamespace(Tk=Window, StringVar=StringVar), None, None, None, cfg, tmp_path)

    assert ui.backend.get() == "hermes"
