import json

import pytest

from vanguard.quality_diagnostics import compare_diagnostics, parse_diagnostics
from vanguard.quality_gates import evaluate_gates, validate_gates
from vanguard.quality_licenses import license_allowed


def test_ruff_baseline_ignores_line_moves_but_counts_duplicates():
    def row(line):
        return {"filename": "src/a.py", "code": "F401", "message": "unused import",
                "location": {"row": line, "column": 1}}

    before = parse_diagnostics("ruff", json.dumps([row(2)]), 1)
    after = parse_diagnostics("ruff", json.dumps([row(9), row(10)]), 1)
    result = compare_diagnostics(before, after)
    assert result["new_count"] == 1
    assert result["existing_count"] == 1
    assert result["resolved_count"] == 0


def test_invalid_or_incomplete_diagnostics_never_pass():
    broken = parse_diagnostics("ruff", "not json", 1)
    empty_failure = parse_diagnostics("ruff", "[]", 1)
    clean = parse_diagnostics("ruff", "[]", 0)
    assert not compare_diagnostics(clean, broken)["ok"]
    assert not compare_diagnostics(clean, empty_failure)["ok"]


def test_compiler_errors_cannot_be_waived_as_baseline_lint():
    message = {"reason": "compiler-message", "message": {"level": "error", "code": {"code": "E0308"},
               "message": "mismatched types", "spans": [{"is_primary": True, "file_name": "src/lib.rs",
                                                           "line_start": 3, "column_start": 2}]}}
    parsed = parse_diagnostics("cargo", json.dumps(message), 101)
    assert not compare_diagnostics(parsed, parsed)["ok"]


def test_cargo_requires_complete_stream_and_compares_clippy_warnings():
    warning = {"reason": "compiler-message", "message": {
        "level": "warning", "code": {"code": "clippy::needless_return"}, "message": "unneeded return",
        "spans": [{"is_primary": True, "file_name": "src/lib.rs", "line_start": 3, "column_start": 2}]}}
    finished = {"reason": "build-finished", "success": True}
    stream = "\n".join(json.dumps(row) for row in (warning, finished))
    parsed = parse_diagnostics("cargo", stream, 0)
    assert parsed["complete"] and len(parsed["items"]) == 1
    assert not parse_diagnostics("cargo", json.dumps(warning), 0)["complete"]
    assert not parse_diagnostics("cargo", json.dumps(finished), 101)["complete"]


def test_typescript_locations_are_stable_and_global_errors_fail_closed():
    before = parse_diagnostics("typescript", "src/a.ts(2,3): error TS2322: Type mismatch", 2)
    after = parse_diagnostics("typescript", "src/a.ts(8,3): error TS2322: Type mismatch", 2)
    assert compare_diagnostics(before, after)["ok"]
    global_error = parse_diagnostics("typescript", "error TS5083: Cannot read file", 2)
    assert not compare_diagnostics(before, global_error)["ok"]


@pytest.mark.parametrize(("expression", "allowed"), [
    ("MIT OR GPL-3.0-only", True), ("MIT AND GPL-3.0-only", False),
    ("(MIT OR Apache-2.0) AND BSD-3-Clause", True), ("UNKNOWN", False),
    ("MIT OR", False), ("MIT OR /", False), ("MIT OR (", False),
    ("Apache-2.0 WITH LLVM-exception", True),
])
def test_spdx_license_policy(expression, allowed):
    assert license_allowed(expression, ["MIT", "Apache-2.0 WITH LLVM-exception", "BSD-3-Clause"]) == allowed


def test_gate_settings_reject_unknown_fields_and_shell_strings():
    with pytest.raises(ValueError):
        validate_gates({"enabled": True, "checks": [{"name": "x", "format": "ruff", "argv": "ruff check"}]})
    with pytest.raises(ValueError):
        validate_gates({"enabled": True, "typo": True})


def test_new_mode_runs_baseline_and_strict_mode_does_not(tmp_path):
    row = {"filename": "a.py", "code": "F401", "message": "unused", "location": {"row": 1}}
    outcome = {"code": 1, "output": json.dumps([row]), "timeout": False}
    settings = {"enabled": True, "profiles": [], "checks": [{"name": "ruff", "format": "ruff", "argv": ["ruff"]}]}
    calls = []

    def candidate(argv, index):
        calls.append("candidate")
        return outcome

    def baseline(argv):
        calls.append("baseline")
        return outcome

    assert evaluate_gates(tmp_path, "unused", settings, candidate, baseline)["ok"]
    assert calls == ["candidate", "baseline"]
    calls.clear()
    assert not evaluate_gates(tmp_path, "unused", {**settings, "mode": "strict"}, candidate, baseline)["ok"]
    assert calls == ["candidate"]


def test_architecture_checks_growth_and_requires_adr(tmp_path):
    from vanguard.launcher import create_project
    from vanguard.process import git
    from vanguard.quality_architecture import check_architecture

    repo = create_project(tmp_path / "repo")
    (repo / "core.py").write_text("x = 1\n" * 6, encoding="utf-8")
    git(repo, "add", "core.py")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@localhost", "commit", "-m", "baseline")
    base = git(repo, "rev-parse", "HEAD")
    policy = {"warn_lines": 3, "max_lines": 5, "architecture_paths": ["core.py"],
              "adr_paths": ["docs/adr/*.md"]}
    (repo / "core.py").write_text("x = 2\n" * 6, encoding="utf-8")
    report = check_architecture(repo, base, policy)
    assert not report["ok"]
    assert {f["reason"] for f in report["findings"]} == {"module_size", "adr_required"}
    (repo / "docs" / "adr").mkdir(parents=True)
    (repo / "docs" / "adr" / "001.md").write_text("Decision", encoding="utf-8")
    assert check_architecture(repo, base, policy)["ok"]
    (repo / "core.py").write_text("x = 2\n" * 7, encoding="utf-8")
    assert not check_architecture(repo, base, policy)["ok"]


def test_license_inventory_covers_locked_packages_and_cannot_override_lock(tmp_path):
    from vanguard.quality_licenses import check_licenses

    (tmp_path / "package-lock.json").write_text(json.dumps({"packages": {
        "": {"name": "app"}, "node_modules/a": {"version": "1", "license": "GPL-3.0-only"},
        "node_modules/b": {"version": "2"}}}), encoding="utf-8")
    (tmp_path / "Cargo.lock").write_text('[[package]]\nname = "c"\nversion = "3"\nsource = "registry+example"\n',
                                         encoding="utf-8")
    (tmp_path / "licenses.json").write_text(json.dumps({"packages": {
        "npm:a@1": "MIT", "npm:b@2": "MIT", "cargo:c@3": "Apache-2.0"}}), encoding="utf-8")
    result = check_licenses(tmp_path, {"locks": ["package-lock.json", "Cargo.lock"],
                                       "allow": ["MIT", "Apache-2.0"], "inventory": "licenses.json"})
    assert result["package_count"] == 3
    assert result["violations"] == [{"package": "npm:a@1", "license": "GPL-3.0-only"}]
    (tmp_path / "licenses.json").write_text('{"packages": {}}', encoding="utf-8")
    assert len(check_licenses(tmp_path, {"locks": ["Cargo.lock"], "allow": ["MIT"],
                                         "inventory": "licenses.json"})["violations"]) == 1


@pytest.mark.parametrize(("name", "content"), [
    ("package-lock.json", "{}"), ("Cargo.lock", "version = 3"), ("uv.lock", "version = 1"),
])
def test_invalid_license_lockfiles_fail_closed(tmp_path, name, content):
    from vanguard.quality_licenses import check_licenses

    (tmp_path / name).write_text(content, encoding="utf-8")
    with pytest.raises(ValueError):
        check_licenses(tmp_path, {"locks": [name], "allow": ["MIT"]})


def test_truncated_output_and_syntax_errors_fail_closed(tmp_path):
    row = {"filename": "a.py", "code": None, "message": "SyntaxError", "location": {"row": 1}}
    assert not parse_diagnostics("ruff", json.dumps([row]), 1)["complete"]
    settings = {"enabled": True, "profiles": [], "checks": [
        {"name": "ruff", "format": "ruff", "argv": ["ruff"]}]}
    result = evaluate_gates(tmp_path, "unused", settings,
                            lambda *_: {"code": 0, "output": "[]", "output_truncated": True},
                            lambda _: pytest.fail("No baseline needed"))
    assert not result["ok"] and result["checks"][0]["status"] == "incomplete"


def test_baseline_checkout_is_removed_and_uses_original_commit(tmp_path):
    from vanguard.launcher import create_project
    from vanguard.process import git
    from vanguard.quality_gates import baseline_runner

    repo = create_project(tmp_path / "repo")
    base = git(repo, "rev-parse", "HEAD")
    (repo / "uncommitted.py").write_text("x = 1", encoding="utf-8")
    checkouts = []

    def execute(argv, cwd):
        checkouts.append(cwd)
        assert not (cwd / "uncommitted.py").exists()
        return {"code": 0, "output": "[]"}

    with baseline_runner(repo, base, execute) as baseline:
        assert baseline(["unused"])["code"] == 0
        baseline(["unused"])
        assert checkouts[0] == checkouts[1]
    assert not checkouts[0].exists()
    assert len(git(repo, "worktree", "list", "--porcelain").split("worktree ")) == 2


def test_real_ruff_compares_existing_and_new_violations(tmp_path, capsys):
    pytest.importorskip("ruff")
    from vanguard.cli import main
    from vanguard.launcher import create_project
    from vanguard.process import git

    repo = create_project(tmp_path / "repo")
    source = repo / "sample.py"
    source.write_text("import os\n", encoding="utf-8")
    git(repo, "add", "sample.py")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@localhost", "commit", "-m", "baseline")
    policy = tmp_path / "policy.toml"
    policy.write_text('[quality.gates]\nenabled = true\nprofiles = []\n'
                      'checks = [{name="ruff", format="ruff", argv=["{python}", "-m", "ruff", '
                      '"check", "--no-cache", "--output-format", "json", "sample.py"]}]\n', encoding="utf-8")
    args = ["quality-check", "--repo", str(repo), "--policy", str(policy)]
    source.write_text("\nimport os\n", encoding="utf-8")
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["checks"][0]["existing_count"] == 1
    source.write_text("import os\nimport sys\n", encoding="utf-8")
    assert main(args) == 1
    assert json.loads(capsys.readouterr().out)["checks"][0]["new_count"] == 1


def test_runner_rejects_new_diagnostics_and_records_reports(tmp_path):
    from vanguard.launcher import create_project
    from vanguard.runner import Orchestrator

    repo = create_project(tmp_path / "repo")
    plan = {"version": 1, "name": "gates", "spec": "Create a module",
            "tasks": [{"id": "one", "title": "Create", "prompt": "Create",
                       "paths": ["a.py"], "checks": [["git", "diff", "--check"]]}],
            "integration_checks": [["git", "diff", "--check"]]}
    script = ("import json,pathlib,sys; p=pathlib.Path('a.py'); "
              "rows=[dict(filename='a.py',code='F401',message='unused',location=dict(row=1))] "
              "if p.exists() else []; print(json.dumps(rows)); sys.exit(bool(rows))")
    settings = {"gates": {"enabled": True, "profiles": [], "checks": [
        {"name": "lint", "format": "ruff", "argv": ["{python}", "-c", script]}]}}

    def worker(task, directory, context):
        (directory / "a.py").write_text("import os\n", encoding="utf-8")
        return {"summary": "done"}

    run_root = tmp_path / "run"
    result = Orchestrator(repo, plan, run_root, worker, quality_settings=settings).execute()
    assert result["status"] == "failed"
    reports = list((run_root / "quality-gates").glob("*.json"))
    assert reports
    assert json.loads(reports[0].read_text(encoding="utf-8"))["checks"][0]["new_count"] == 1


def test_cli_runs_trusted_config_and_reports_exit_status(tmp_path, capsys):
    from vanguard.cli import main
    from vanguard.launcher import create_project

    repo = create_project(tmp_path / "repo")
    config = tmp_path / "gates.toml"
    config.write_text('[quality.gates]\nenabled = true\nprofiles = []\n'
                      'checks = [{name="test", format="exit", argv=["{python}", "-c", "exit(1)"]}]\n',
                      encoding="utf-8")
    assert main(["quality-check", "--repo", str(repo), "--policy", str(config)]) == 1
    assert json.loads(capsys.readouterr().out)["checks"][0]["status"] == "failed"


def test_missing_quality_tool_is_reported_as_incomplete(tmp_path, capsys):
    from vanguard.cli import main
    from vanguard.launcher import create_project

    repo = create_project(tmp_path / "repo")
    policy = tmp_path / "policy.toml"
    missing = (tmp_path / "missing-tool.exe").as_posix()
    policy.write_text('[quality.gates]\nenabled = true\nprofiles = []\n'
                      f'checks = [{{name="lint", format="ruff", argv=[{json.dumps(missing)}]}}]\n',
                      encoding="utf-8")
    assert main(["quality-check", "--repo", str(repo), "--policy", str(policy)]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["checks"][0]["status"] == "incomplete"
    assert report["checks"][0]["code"] == 127


def test_auto_profile_cannot_be_removed_by_deleting_manifest(tmp_path):
    from vanguard.launcher import create_project
    from vanguard.process import git
    from vanguard.quality_gates import resolve_checks

    repo = create_project(tmp_path / "repo")
    (repo / "pyproject.toml").write_text("[project]\nname = 'sample'\n", encoding="utf-8")
    (repo / "old.py").write_text("x = 1\n", encoding="utf-8")
    git(repo, "add", "pyproject.toml", "old.py")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@localhost", "commit", "-m", "baseline")
    base = git(repo, "rev-parse", "HEAD")
    (repo / "pyproject.toml").unlink()
    (repo / "new.py").write_text("y = 2\n", encoding="utf-8")
    checks = resolve_checks(repo, {"profiles": ["auto"]}, base)
    assert [c["name"] for c in checks] == ["ruff", "ruff-format"]
    assert "new.py" in checks[1]["argv"]
    assert "old.py" not in checks[1]["argv"]


def test_runner_accepts_existing_debt_and_verifies_final(tmp_path):
    from vanguard.launcher import create_project
    from vanguard.runner import Orchestrator

    repo = create_project(tmp_path / "repo")
    plan = {"version": 1, "name": "gates", "spec": "Create a module",
            "tasks": [{"id": "one", "title": "Create", "prompt": "Create",
                       "paths": ["a.py"], "checks": [["git", "diff", "--check"]]}],
            "integration_checks": [["git", "diff", "--check"]]}
    script = ("import json,sys; print(json.dumps([dict(filename='legacy.py',code='F401',"
              "message='unused',location=dict(row=1))])); sys.exit(1)")
    settings = {"gates": {"enabled": True, "profiles": [], "checks": [
        {"name": "lint", "format": "ruff", "argv": ["{python}", "-c", script]}]}}

    def worker(task, directory, context):
        (directory / "a.py").write_text("value = 1\n", encoding="utf-8")
        return {"summary": "done"}

    run_root = tmp_path / "run"
    result = Orchestrator(repo, plan, run_root, worker, quality_settings=settings).execute()
    assert result["status"] == "complete"
    reports = [json.loads(p.read_text(encoding="utf-8")) for p in (run_root / "quality-gates").glob("*.json")]
    assert {r["phase"] for r in reports} == {"acceptance", "integration", "final"}
    assert all(r["ok"] and r["checks"][0]["existing_count"] == 1 for r in reports)
