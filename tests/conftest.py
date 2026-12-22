import pytest


@pytest.fixture(autouse=True)
def isolate_test_git_identity_and_client_configuration(monkeypatch):
    # Tests must not write pilot telemetry or load a developer's local model.
    monkeypatch.setenv("VANGUARD_ONNX_SHADOW", "0")
    for name in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(name, "Vanguard Test")
    for name in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(name, "test@localhost")
    for name in ("XDG_CONFIG_HOME", "CODEX_HOME", "PI_CODING_AGENT_DIR", "VANGUARD_OPENCODE_EXE"):
        monkeypatch.delenv(name, raising=False)
