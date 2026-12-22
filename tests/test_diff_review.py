import subprocess

from vanguard.diff_review import review_diff


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def test_review_reports_added_risks_without_source_text(tmp_path):
    git(tmp_path, "init")
    git(tmp_path, "config", "user.email", "test@example.com")
    git(tmp_path, "config", "user.name", "Test")
    path = tmp_path / "app.py"
    path.write_text("value = 1\n", encoding="utf-8")
    git(tmp_path, "add", "app.py")
    git(tmp_path, "commit", "-m", "baseline")
    path.write_text("value = 1\nresult = eval(secret_input)\n", encoding="utf-8")
    (tmp_path / "new.py").write_text("run(shell=True)\n", encoding="utf-8")
    report = review_diff(tmp_path)
    assert {(f["path"], f["line"], f["rule"]) for f in report["findings"]} == {
        ("app.py", 2, "dynamic-execution"), ("new.py", 1, "shell-execution")}
    assert "secret_input" not in str(report)


def test_invalid_base_fails(tmp_path):
    git(tmp_path, "init")
    import pytest

    with pytest.raises(ValueError):
        review_diff(tmp_path, "--bad-ref")


def test_cli_and_mcp_service_report_untracked_files(tmp_path, capsys):
    import json

    from vanguard.cli import main
    from vanguard.mcp_server import VanguardMCPService

    git(tmp_path, "init")
    git(tmp_path, "-c", "user.email=test@example.com", "-c", "user.name=Test",
        "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-m", "baseline")
    (tmp_path / "new.py").write_text("breakpoint()\n", encoding="utf-8")
    assert main(["diff-review", "--repo", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)["findings"][0]["rule"] == "debugger"
    assert VanguardMCPService().diff_review(tmp_path)["findings"][0]["rule"] == "debugger"
