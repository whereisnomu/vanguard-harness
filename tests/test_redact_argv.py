from vanguard.process import run
from vanguard.redact import redact_argv


def test_credential_flags_and_environment_values_are_removed():
    assert redact_argv(["tool", "--api-key", "plain-value", "--token=plain-value", "known-value"],
                       ["known-value"]) == [
        "tool", "--api-key", "[redacted]", "--token=[redacted]", "[redacted]",
    ]


def test_check_result_does_not_persist_credential_arguments(tmp_path, monkeypatch):
    monkeypatch.setenv("EXAMPLE_SECRET", "plain-value")
    result = run(["{python}", "-c", "print('ok')", "--token", "plain-value"], tmp_path)
    assert result["code"] == 0
    assert "plain-value" not in repr(result)
