"""Regression tests for configuration discovery, the derived gate and hardening."""

import json
import os
from pathlib import Path

import pytest

from vanguard import client_sessions, paths, redact, storage
from vanguard.coordination import FileLock
from vanguard.gate import evaluate
from vanguard.mcp_server import _plan_summary
from vanguard.process import process_alive


def _plan(*checks, paths_=("src/app.py",), risk="low", gate=False):
    return {"name": "Fixture", "risk_review": {"risk": risk, "human_gate_required": gate},
            "tasks": [{"id": "t1", "title": "Do the work", "paths": list(paths_),
                       "checks": [list(check) for check in checks]}]}


def test_config_resolution_prefers_argument_then_environment_then_project_then_user(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    explicit = tmp_path / "explicit.toml"
    environment = tmp_path / "environment.toml"
    user_home = tmp_path / "data"
    for path in (explicit, environment):
        path.write_text("default_profile = 'lmstudio'\n", encoding="utf-8")

    monkeypatch.chdir(project)
    monkeypatch.setenv(paths.HOME_ENV, str(user_home))
    monkeypatch.setenv(paths.INSTALL_ENV, str(tmp_path / "install"))
    monkeypatch.delenv(paths.CONFIG_ENV, raising=False)
    assert paths.resolve_config(None) == (None, paths.MISSING)

    user_home.mkdir()
    (user_home / "harness.toml").write_text("default_profile = 'lmstudio'\n", encoding="utf-8")
    assert paths.resolve_config(None) == (user_home / "harness.toml", paths.USER)

    (project / "harness.toml").write_text("default_profile = 'lmstudio'\n", encoding="utf-8")
    assert paths.resolve_config(None) == (project / "harness.toml", paths.PROJECT)

    monkeypatch.chdir(elsewhere)
    assert paths.resolve_config(None) == (user_home / "harness.toml", paths.USER)

    monkeypatch.setenv(paths.CONFIG_ENV, str(environment))
    assert paths.resolve_config(None) == (environment, paths.ENVIRONMENT)
    assert paths.resolve_config(str(explicit)) == (explicit, paths.ARGUMENT)


def test_state_lives_beside_configuration_and_defaults_to_the_data_directory(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.HOME_ENV, str(tmp_path / "data"))
    monkeypatch.setenv(paths.INSTALL_ENV, str(tmp_path / "install"))
    monkeypatch.chdir(tmp_path)
    info = paths.describe()
    assert info["config"]["source"] == paths.MISSING
    assert Path(info["state"]) == tmp_path / "data" / ".vanguard"

    config = tmp_path / "repo" / "harness.toml"
    config.parent.mkdir()
    config.write_text("default_profile = 'lmstudio'\n", encoding="utf-8")
    assert Path(paths.describe(str(config))["state"]) == config.parent / ".vanguard"


def test_packaged_defaults_are_expanded_and_usable_without_init(tmp_path, monkeypatch):
    install = tmp_path / "install"
    monkeypatch.setenv(paths.INSTALL_ENV, str(install))
    plain = paths.default_config()
    assert "__INSTALL__" not in json.dumps(plain)
    assert plain["default_profile"] == "openai_compatible"
    assert plain["profiles"]["lmstudio"]["backend"] == "local"
    assert plain["checks"]["inherit_env"] is False

    (install / ".tools").mkdir(parents=True)
    bundled = paths.default_config()
    assert bundled["default_profile"] == "openai_compatible"
    assert bundled["profiles"]["codex"]["executable"].startswith(install.as_posix())


def test_packaged_skills_match_the_checkout_copies():
    root = Path(__file__).resolve().parents[1]
    checkout = root / ".agents" / "skills"
    assets = root / "src" / "vanguard" / "assets" / "skills"
    if not assets.is_dir():
        pytest.skip("packaged skills are only present in a built package")
    for source in sorted(checkout.glob("vanguard-*/SKILL.md")):
        packaged = assets / source.parent.name / "SKILL.md"
        assert packaged.is_file(), f"{source.parent.name} is missing from the package"
        assert packaged.read_bytes() == source.read_bytes()


def test_plan_with_a_shell_check_requires_approval_even_when_declared_low_risk():
    decision = evaluate(_plan(["powershell", "-Command", "Remove-Item -Recurse ."]))
    assert decision["required"] is True
    assert any("power shell" in reason.replace("-", " ") or "outside the read-only" in reason
               for reason in decision["summary"])


def test_plan_with_only_read_only_checks_and_ordinary_paths_needs_no_gate():
    decision = evaluate(_plan(["git", "status", "--porcelain"], ["python", "-m", "pytest", "-q"]))
    assert decision["required"] is False
    assert decision["derived"]["reasons"] == []


def test_sensitive_paths_and_escaping_paths_require_approval():
    assert evaluate(_plan(["git", "status"], paths_=(".github/workflows/ci.yml",)))["required"]
    assert evaluate(_plan(["git", "status"], paths_=("../outside.txt",)))["required"]


def test_a_declared_gate_still_requires_approval():
    assert evaluate(_plan(["git", "status"], risk="high", gate=True))["required"]


def test_integration_checks_go_through_the_same_gate():
    plan = {"name": "Fixture", "risk_review": {"risk": "low", "human_gate_required": False},
            "tasks": [{"id": "a", "checks": [["git", "status"]], "paths": ["src/app.py"]}],
            "integration_checks": [["python", "-c", "print(1)"]]}
    decision = evaluate(plan)
    assert decision["required"] is True
    assert "Task integration" in decision["summary"][0]

    plan["integration_checks"] = [["python", "-m", "pytest", "-q"]]
    assert evaluate(plan)["required"] is False


def test_plan_summary_shows_commands_instead_of_their_count():
    summary = _plan_summary(_plan(["git", "status"]))
    assert summary["tasks"][0]["checks"] == [["git", "status"]]
    assert summary["approval"]["required"] is False


def test_redaction_removes_environment_values_and_credential_shapes():
    secrets = redact.secrets_from_environ({"LM_STUDIO_API_TOKEN": "token-value-123456"}, minimum=8)
    assert secrets == ["token-value-123456"]
    text = redact.redact("token token-value-123456 and sk-abcdefghijklmnop", secrets)
    assert "token-value-123456" not in text
    assert "sk-abcdefghijklmnop" not in text


def test_session_titles_are_redacted_like_excerpts():
    title = client_sessions._title("deploy with sk-abcdefghijklmnop and ghp_" + "a" * 20, "fallback")
    assert "sk-abcdefghijklmnop" not in title
    assert "ghp_" + "a" * 20 not in title


def test_atomic_write_retries_a_transient_permission_error(tmp_path, monkeypatch):
    target = tmp_path / "state.json"
    real_replace = os.replace
    calls = {"count": 0}

    def flaky(source, destination):
        calls["count"] += 1
        if calls["count"] < 3:
            raise PermissionError(13, "file is in use", str(destination))
        return real_replace(source, destination)

    monkeypatch.setattr(storage.os, "replace", flaky)
    storage.save_json(target, {"status": "running"})
    assert json.loads(target.read_text(encoding="utf-8")) == {"status": "running"}
    assert calls["count"] == 3


def test_file_lock_does_not_grow_its_file(tmp_path):
    path = tmp_path / "claims.lock"
    for _ in range(3):
        with FileLock(path, blocking=True):
            pass
    assert path.stat().st_size == 1


def test_process_probe_recognises_a_live_and_a_dead_pid():
    assert process_alive(os.getpid()) is True
    assert process_alive(-1) is False
    assert process_alive(2 ** 31) is False
