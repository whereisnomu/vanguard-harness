import json
from pathlib import Path

import pytest

from vanguard import cli


@pytest.fixture
def entry(tmp_path, monkeypatch, capsys):
    cfg = tmp_path / "harness.toml"
    cfg.write_text('default_profile = "lmstudio"\n[profiles.lmstudio]\nbackend = "local"\n', encoding="utf-8")
    planner_calls = []

    class Planner:
        def complete(self, messages):
            plan = {"version": 1, "name": "Fixture", "spec": "A model-authored draft.",
                    "tasks": [{"id": "fixture", "title": "Fixture", "prompt": "Implement the slice",
                               "classification": {"intent": "implement", "domain": "software",
                                                  "rationale": "Fixture", "confidence": 1,
                                                  "tools": [], "unavailable": []},
                               "paths": ["result.txt"], "checks": [["{python}", "-V"]]}],
                    "integration_checks": [["{python}", "-V"]]}
            return {"content": json.dumps(plan)}, {}

    def planner_for(*args):
        planner_calls.append(args)
        return Planner()

    monkeypatch.setattr(cli, "planner_for", planner_for)
    monkeypatch.setattr(cli, "git", lambda *a: "README.md")
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: False)

    def run(*args, expected=0):
        code = cli.main(["--config", str(cfg), *map(str, args)])
        output = capsys.readouterr()
        assert code == expected, output.out + output.err
        return json.loads(output.out), output.err

    return run, planner_calls


def test_plan_waits_and_resumes_with_only_unanswered_questions(tmp_path, entry):
    run, planner_calls = entry
    request = tmp_path / "request.md"
    request.write_text("Сравни JSON и TOML", encoding="utf-8")
    out = tmp_path / "plan.json"
    waiting, _ = run("plan", "--repo", tmp_path, "--out", out, "--request-file", request, expected=75)
    assert waiting["status"] == "awaiting_requirements"
    assert [gap["id"] for gap in waiting["gaps"]] == ["metric", "comparison_method"]
    assert all(gap["question"].endswith("?") for gap in waiting["gaps"])
    assert not out.exists() and not planner_calls

    job = Path(waiting["job_dir"])
    request.unlink()  # Resume uses the snapshot, not the source file or Python memory.
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"metric": "Задержка p95", "comparison_method": "", "typo": "unknown"}),
                       encoding="utf-8")
    partial, stderr = run("resume", job, "--answers-file", answers, expected=75)
    assert [gap["id"] for gap in partial["gaps"]] == ["comparison_method"]
    assert partial["answer_errors"] == {"comparison_method": "invalid_value", "typo": "unknown_id"}
    assert "Задержка" not in json.dumps(partial, ensure_ascii=False) + stderr
    assert not out.exists() and not planner_calls

    restored, _ = run("resume", job, expected=75)
    assert restored["gaps"] == partial["gaps"]
    answers.write_text(json.dumps({"comparison_method": "На одинаковых данных"}), encoding="utf-8")
    run("resume", job, "--answers-file", answers)
    assert len(planner_calls) == 1
    saved = cli.load(out)
    from vanguard.agents import messages_for

    worker = messages_for(saved["tasks"][0], tmp_path, {"spec": saved["spec"], "goal": saved["goal"]},
                          backend="codex")
    _, marker, spec = worker[1]["content"].partition("\n\nFull controller specification:\n")
    assert marker and spec.endswith("\nEnd of controller specification.")
    assert "Задержка p95" in spec and "На одинаковых данных" in spec
    assert "A model-authored draft." in spec


def test_research_init_waits_without_scaffolding_and_keeps_requirements_in_charter(tmp_path, entry, monkeypatch):
    from vanguard import research

    monkeypatch.setattr(research, "git", lambda repo, *_: str(repo))
    monkeypatch.setattr(research, "run", lambda *_: {"code": 1})
    run, planner_calls = entry
    question = "Исследуй, какие форматы конфигурации поддерживает Python"
    waiting, _ = run("research", "init", "--repo", tmp_path, "--slug", "config-study", "--question", question,
                     expected=75)
    assert [gap["id"] for gap in waiting["gaps"]] == ["search_scope", "source_trust"]
    assert not (tmp_path / "research").exists() and not planner_calls
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"search_scope": "Документация Python 3.12",
                                   "source_trust": "Только официальная документация"}), encoding="utf-8")
    result, _ = run("resume", waiting["job_dir"], "--answers-file", answers)
    assert result["status"] == "initialized"
    workspace = Path(result["workspace"])
    charter = (workspace / "charter.md").read_text(encoding="utf-8")
    assert "Документация Python 3.12" in charter and "Только официальная документация" in charter
    state = json.loads((workspace / "state.json").read_text(encoding="utf-8"))
    assert state["question"] == question
    assert "официальная документация" not in (workspace / "events.jsonl").read_text(encoding="utf-8")
    assert not planner_calls


@pytest.mark.parametrize("route", ["import", "bundle-import"])
def test_import_formalizes_only_the_confirmed_target_and_resumes(tmp_path, entry, monkeypatch, capsys, route):
    import re

    from vanguard import client_sessions, launcher, mcp_server, session_bundle

    run, planner_calls = entry
    target = "Сравни JSON и TOML"
    # Historical messages are not evidence of requirements for the new target task.
    history = [{"role": "user", "text": "Метрика: Задержка p95; Способ сравнения: на одинаковых данных"}]
    session_id = "harness:0123456789ab"
    monkeypatch.setattr(client_sessions, "show_session", lambda *_a, **_kw: {
        "status": "ok", "id": session_id, "messages": history})
    monkeypatch.setattr(client_sessions, "_git_root", lambda repo: Path(repo))
    monkeypatch.setattr(mcp_server, "_git_root", lambda repo: Path(repo))
    monkeypatch.setattr(mcp_server, "planner_for", cli.planner_for)
    monkeypatch.setattr(launcher, "git", lambda repo, command, *args: {
        "rev-parse": "base", "status": "", "ls-files": "README.md"}[command])
    if route == "import":
        args = ["--client", "harness", "--id", session_id]
    else:
        bundle = tmp_path / "bundle.json"
        payload = {"version": 1, "client": "harness", "messages": history}
        bundle.write_text(json.dumps({"payload": payload, "sha256": session_bundle._digest(payload)}),
                          encoding="utf-8")
        args = [bundle]
    command = ["sessions", route, *args, "--repo", tmp_path, "--task", target]
    untouched, _ = run(*command, expected=1)
    assert untouched["status"] == "interactive-required" and not planner_calls
    assert not (tmp_path / ".vanguard" / "jobs").exists()

    def confirm():
        preview = capsys.readouterr().out
        challenge = re.search(r"IMPORT [0-9A-F]{12} [0-9A-F]{8}", preview)
        assert challenge and target in preview
        return challenge[0]

    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(cli.sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr(cli.sys.stderr, "isatty", lambda: False)
    monkeypatch.setattr("builtins.input", confirm)
    waiting, _ = run(*command, expected=75)
    assert waiting["status"] == "awaiting_requirements" and waiting["started"] is False
    assert [gap["id"] for gap in waiting["gaps"]] == ["metric", "comparison_method"]
    assert not planner_calls and not (Path(waiting["job_dir"]) / "plan.json").exists()

    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"metric": "Расход памяти", "comparison_method": "на одном стенде"}),
                       encoding="utf-8")
    result, _ = run("resume", waiting["job_dir"], "--answers-file", answers)
    assert result["status"] == "planned" and len(planner_calls) == 1
    assert Path(result["plan_path"]).parent == Path(waiting["job_dir"])
    saved = cli.load(result["plan_path"])
    assert "Расход памяти" in saved["spec"] and "на одном стенде" in saved["spec"]
    assert "Задержка p95" not in saved["spec"]
