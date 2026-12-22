import json

from vanguard.client_identity import detect_client
from vanguard.cli import main


def test_handshake_beats_inherited_environment_and_does_not_guess_provider(tmp_path):
    result = detect_client({"name": "opencode", "version": "1.2.3"},
                           {"CODEX_THREAD_ID": "secret-session", "OPENAI_API_KEY": "secret-key"}, home=tmp_path)
    assert result["client"] == "opencode"
    assert result["source"] == "mcp-initialize"
    assert result["provider"] is None and result["model"] is None
    assert "secret" not in json.dumps(result)


def test_environment_fallback_and_ambiguous_evidence():
    assert detect_client(environ={"PI_CODING_AGENT_DIR": "private"})["client"] == "pi"
    result = detect_client(environ={"CODEX_THREAD_ID": "private", "OPENCODE_SESSION_ID": "private"})
    assert result["client"] is None and result["source"] == "ambiguous"
    assert detect_client(environ={"OPENAI_API_KEY": "private"})["client"] is None


def test_registration_hint_resolves_generic_handshake_but_never_overrides_known_client():
    env = {"VANGUARD_CLIENT_HINT": "pi", "CODEX_THREAD_ID": "inherited"}
    result = detect_client({"name": "mcp"}, env)
    assert result["client"] == "pi" and result["source"] == "client-registration"
    result = detect_client({"name": "codex-mcp-client"}, env)
    assert result["client"] == "codex" and result["hint_conflict"] is True
    assert detect_client(environ={"VANGUARD_CLIENT_HINT": "invalid"})["client"] is None


def test_declared_model_and_provider_are_bounded_and_never_return_credentials():
    result = detect_client({"name": "codex-mcp-client"},
                           {"VANGUARD_CLIENT_PROVIDER": "openai", "VANGUARD_CLIENT_MODEL": "gpt-5.2"})
    assert result["client"] == "codex"
    assert result["provider"] == "openai" and result["model"] == "gpt-5.2"
    assert result["provider_source"] == "declared"
    bad = detect_client(environ={"VANGUARD_CLIENT_PROVIDER": "sk-secret", "VANGUARD_CLIENT_MODEL": "x\nsecret"})
    assert bad["provider"] is None and bad["model"] is None


def test_cli_reports_identity_without_a_model_call(monkeypatch, capsys):
    monkeypatch.setenv("VANGUARD_CLIENT_PROVIDER", "local")
    assert main(["client-info"]) == 0
    assert json.loads(capsys.readouterr().out)["provider"] == "local"


def test_client_defaults_are_inferred_without_exposing_other_config(tmp_path):
    opencode = tmp_path / ".config" / "opencode"
    opencode.mkdir(parents=True)
    (opencode / "opencode.jsonc").write_text(
        '{ // comment\n "model": "openrouter/vendor/model", "apiKey": "sk-secret", }', encoding="utf-8")
    result = detect_client({"name": "opencode"}, {}, home=tmp_path)
    assert result["provider"] == "openrouter" and result["model"] == "vendor/model"
    assert result["provider_source"] == result["model_source"] == "configured-default"
    assert "secret" not in json.dumps(result)


def test_pi_and_codex_defaults_and_invalid_config(tmp_path):
    pi = tmp_path / ".pi" / "agent"
    pi.mkdir(parents=True)
    (pi / "settings.json").write_text('{"defaultProvider":"anthropic","defaultModel":"claude"}', encoding="utf-8")
    codex = tmp_path / ".codex"
    codex.mkdir()
    config = codex / "config.toml"
    config.write_text('model = "gpt-5"\nmodel_provider = "openai"\n', encoding="utf-8")
    assert detect_client({"name": "pi"}, {}, home=tmp_path)["provider"] == "anthropic"
    assert detect_client({"name": "codex"}, {}, home=tmp_path)["model"] == "gpt-5"
    config.write_text('model = "gpt-5"\n', encoding="utf-8")
    assert detect_client({"name": "codex"}, {}, home=tmp_path)["provider"] == "openai"
    config.write_text('invalid = [', encoding="utf-8")
    assert detect_client({"name": "codex"}, {}, home=tmp_path)["model"] is None
