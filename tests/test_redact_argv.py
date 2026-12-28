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


def test_check_output_and_log_hide_credential_arguments(tmp_path):
    from vanguard.check_logs import read_log

    result = run(["{python}", "-c", "import sys; print(sys.argv[-1])", "--token", "plain-value"],
                 tmp_path, log_root=tmp_path)
    assert "plain-value" not in repr(result)
    assert "plain-value" not in read_log(tmp_path, result["log_ref"])["text"]


def test_check_argv_hides_repeated_and_explicit_secrets(tmp_path):
    result = run(["{python}", "-c", "print('ok')", "--token", "plain-value", "--copy", "plain-value",
                  "extra-secret"], tmp_path, log_secrets=["extra-secret"])
    assert "plain-value" not in repr(result)
    assert "extra-secret" not in repr(result)
