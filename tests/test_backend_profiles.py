import json
from types import SimpleNamespace

import pytest

from vanguard import cli
from vanguard.profiles import resolve_profile


@pytest.mark.parametrize("transport", [{}, {"transport": "fcc"}], ids=["legacy-direct", "fcc"])
@pytest.mark.parametrize("key_env", [
    "PATH", "pAtH", "PATHEXT", "pAtHeXt", "SYSTEMROOT", "sYsTeMrOoT",
    "WINDIR", "wInDiR", "SYSTEMDRIVE", "sYsTeMdRiVe", "COMSPEC", "cOmSpEc",
    "TEMP", "tEmP", "TMP", "tMp", "TMPDIR", "tMpDiR", "LANG", "lAnG", "LC_ALL", "lC_aLl",
])
def test_claude_profile_rejects_reserved_credential_names(transport, key_env):
    profile = {"backend": "claude", "key_env": key_env, **transport}
    with pytest.raises(ValueError, match="reserved execution variable"):
        resolve_profile({"profiles": {"claude": profile}}, "claude")


@pytest.mark.parametrize(("settings", "expected"), [
    ({"transport": "fcc"}, "ANTHROPIC_AUTH_TOKEN"),
    ({"transport": "direct"}, "ANTHROPIC_API_KEY"),
    ({"transport": "fcc", "key_env": "Custom_Claude_Secret"}, "Custom_Claude_Secret"),
    ({"key_env": "Custom_Claude_Secret"}, "Custom_Claude_Secret"),
])
def test_claude_profile_preserves_supported_credential_names(settings, expected):
    profile = {"backend": "claude", **settings}
    _, selected = resolve_profile({"profiles": {"claude": profile}}, "claude")
    assert selected["key_env"] == expected


@pytest.mark.parametrize(("profile", "backend"), [
    (None, "openai-compatible"), ("lmstudio", "local"), ("hermes", "hermes")
])
def test_cli_plan_uses_default_or_explicit_profile(tmp_path, monkeypatch, profile, backend):
    request = tmp_path / "request.txt"
    request.write_text("Create a file", encoding="utf-8")
    seen = []
    authorized = []
    monkeypatch.setattr(cli, "git", lambda *args: "")
    monkeypatch.setattr(cli, "authorize_codex",
                        lambda selected, root, account_status: authorized.append(selected["backend"]))
    monkeypatch.setattr(cli, "planner_for", lambda selected, *args: seen.append(selected["backend"]))
    monkeypatch.setattr(cli, "make_plan", lambda *args, **kwargs: {
        "tasks": [], "goal": {"objective": "Create a file", "success_criteria": ["File exists"],
                              "status": "active", "next_action": "write", "source": "planner"}})

    args = ["plan", "--request-file", str(request), "--repo", str(tmp_path), "--out", str(tmp_path / "plan.json")]
    if profile:
        args.extend(["--profile", profile])
    assert cli.main(args) == 0
    assert seen == [backend]
    assert authorized == [backend]


def test_cli_resume_without_saved_profile_requires_explicit_choice(tmp_path, monkeypatch, capsys):
    (tmp_path / "state.json").write_text(json.dumps({"repo": str(tmp_path)}), encoding="utf-8")
    monkeypatch.setattr(cli, "load", lambda path: {"tasks": [{}]})
    result = {"status": "complete", "integration_branch": None, "integration_path": None, "tasks": {}}
    monkeypatch.setattr(cli, "Orchestrator", lambda *a, **kw: SimpleNamespace(execute=lambda: result))

    assert cli.main(["resume", str(tmp_path)]) == 1
    assert "Specify --profile explicitly" in capsys.readouterr().err
    assert cli.main(["resume", str(tmp_path), "--profile", "lmstudio"]) == 0


def test_cli_reports_hermes_failure_without_trying_another_planner(tmp_path, monkeypatch, capsys):
    request = tmp_path / "request.txt"
    request.write_text("Create a file", encoding="utf-8")
    output = tmp_path / "plan.json"
    seen = []

    def unavailable(selected, *args):
        seen.append(selected["backend"])
        raise ValueError("Hermes unavailable")

    monkeypatch.setattr(cli, "git", lambda *args: "")
    monkeypatch.setattr(cli, "planner_for", unavailable)

    args = ["plan", "--request-file", str(request), "--repo", str(tmp_path), "--out", str(output),
            "--profile", "hermes"]
    assert cli.main(args) == 1
    assert seen == ["hermes"]
    assert "Hermes unavailable" in capsys.readouterr().err
    assert not output.exists()


def test_cli_run_dispatches_documented_default_profile_worker(tmp_path, monkeypatch):
    selected = []
    authorized = []
    task = {"role": "implementer"}
    monkeypatch.setattr(cli, "load", lambda path: {"tasks": [task]})
    monkeypatch.setattr(cli, "authorize_codex",
                        lambda profile, root, account_status: authorized.append(profile["backend"]))

    def worker_for(profile, *args):
        selected.append((profile["backend"], profile.get("model"), profile.get("reasoning_effort")))
        return lambda *args: None

    def orchestrator(*args, worker, **kwargs):
        def execute():
            worker(task, tmp_path, {"envelope": {}})
            return {"status": "complete", "integration_branch": None, "integration_path": None, "tasks": {}}

        return SimpleNamespace(execute=execute)

    monkeypatch.setattr(cli, "worker_for", worker_for)
    monkeypatch.setattr(cli, "Orchestrator", orchestrator)
    assert cli.main(["run", "plan.json", "--repo", str(tmp_path), "--run-dir", str(tmp_path)]) == 0
    assert selected == [("openai-compatible", None, None)]
    assert authorized == ["openai-compatible"]


@pytest.mark.parametrize(("choice", "profile", "backend"), [
    ("", "codex_luna_max", "codex"), ("codex", "codex", "codex"), ("hermes", "hermes", "hermes")
])
def test_menu_uses_configured_default_and_authorizes_codex(tmp_path, monkeypatch, choice, profile, backend):
    from vanguard import launcher

    repo = tmp_path / "project"
    repo.mkdir()
    (repo / "README.md").touch()
    config = {
        "default_profile": "codex_luna_max",
        "profiles": {
            "hermes": {"backend": "hermes"},
            "codex": {"backend": "codex"},
            "codex_luna_max": {"backend": "codex", "model": "gpt-6-luna", "reasoning_effort": "max"},
        },
    }
    answers = iter(["1", str(repo), "Create a file", ".", choice, "0"])
    auth = []
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    monkeypatch.setattr(launcher, "git", lambda *args: "")
    monkeypatch.setattr(launcher, "codex_account_status", lambda *args, require_chatgpt: auth.append(require_chatgpt))
    monkeypatch.setattr(cli, "planner_for", lambda selected, *args: selected["backend"])
    selected = []

    def execute(repo, request, jobs, planner, model, approve, **options):
        selected.append((planner, options["worker_profile"]))
        return {"status": "planned"}

    monkeypatch.setattr(launcher, "execute_request", execute)

    assert launcher.menu(config, tmp_path) == 0
    assert selected == [(backend, profile)]
    assert auth == ([True] if backend == "codex" else [])
