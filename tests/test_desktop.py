import json
import subprocess
import sys
from contextlib import nullcontext
from types import SimpleNamespace

from vanguard.desktop import research_resume_prompt, run_cli_stream


def test_desktop_streams_cli_without_a_windows_console(tmp_path, monkeypatch):
    observed_flags = []
    output = []

    def fake_popen(argv, **kwargs):
        observed_flags.append(kwargs.get("creationflags"))
        return nullcontext(SimpleNamespace(stdout=["progress\n"], wait=lambda: 0))

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    assert run_cli_stream(["status"], tmp_path, output.append) == 0
    assert output == ["progress"]
    assert observed_flags == [0x08000000]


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


def test_desktop_uses_configured_default_over_legacy_codex_preference(tmp_path, monkeypatch):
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
    cfg = {"default_profile": "api", "profiles": {
        "api": {"backend": "openai-compatible", "base_url": "http://127.0.0.1:1234/v1"},
        "hermes": {"backend": "hermes"}, "codex": {"backend": "codex"}}}
    ui = VanguardDesktop(SimpleNamespace(Tk=Window, StringVar=StringVar), None, None, None, cfg, tmp_path)

    assert ui.backend.get() == "api"
