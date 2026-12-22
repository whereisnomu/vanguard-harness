import json
import subprocess

import pytest

from vanguard import cli, update
from vanguard.update import build_update_plan, check_for_update, parse_version, run_update


def test_parse_version_accepts_tags_and_suffixes():
    assert parse_version("v0.12.2") == (0, 12, 2)
    assert parse_version("0.12") == (0, 12, 0)
    assert parse_version("0.12.2-rc.1") == (0, 12, 2)
    with pytest.raises(ValueError):
        parse_version("release")


def test_check_for_update_compares_release_tag_against_current_version():
    calls = []

    def fetch(url, timeout):
        calls.append((url, timeout))
        return {"tag_name": "v0.13.0"}

    result = check_for_update(current="0.12.2", fetch=fetch)
    assert result["status"] == "update-available"
    assert result["latest"] == "v0.13.0"
    assert calls[0][0].endswith("/repos/whereisnomu/vanguard-harness/releases/latest")
    assert check_for_update(current="0.12.2", fetch=lambda *_: {"tag_name": "v0.12.2"})["status"] \
        == "up-to-date"
    assert check_for_update(current="0.13.0", fetch=lambda *_: {"tag_name": "v0.13.0"})["status"] \
        == "up-to-date"


def test_check_for_update_reports_unknown_without_raising():
    def broken(*_args, **_kwargs):
        raise OSError("network disabled")

    result = check_for_update(current="0.12.2", fetch=broken)
    assert result["status"] == "unknown"
    assert result["latest"] is None
    assert "network disabled" in result["error"]


def test_package_update_dry_run_and_apply_use_requested_version(tmp_path):
    calls = []

    def fake_run(argv, cwd, timeout, **kwargs):
        calls.append((argv, cwd, timeout, kwargs))
        return {"code": 0, "output": "installed"}

    common = {"fetch": lambda *_: {"tag_name": "v0.99.0"}, "package_dir": tmp_path / "site-packages" / "vanguard"}
    dry = run_update(current="0.12.2", dry_run=True, root=tmp_path, **common)
    assert dry["status"] == "planned"
    assert dry["plan"]["manager"] == "pip"
    assert "--upgrade" in dry["plan"]["argv"]
    assert "vanguard-harness==0.99.0" in dry["plan"]["argv"]
    assert calls == []

    applied = run_update(current="0.12.2", root=tmp_path, runner=fake_run, **common)
    assert applied["status"] == "updated"
    assert applied["updated"] is True
    assert calls[0][0] == dry["plan"]["argv"]
    assert calls[0][1] == str(tmp_path.resolve())
    assert calls[0][3]["inherit_env"] is True


def test_update_skips_when_current_and_honors_check_only(tmp_path):
    calls = []
    result = run_update(current="0.12.2", check_only=True, root=tmp_path,
                        fetch=lambda *_: {"tag_name": "v0.99.0"},
                        runner=lambda *a, **k: calls.append(a))
    assert result["status"] == "update-available"
    assert result["updated"] is False
    assert "plan" not in result
    assert calls == []


def test_uv_tool_installation_uses_uv_upgrade(tmp_path):
    plan = build_update_plan(root=tmp_path, package_dir=tmp_path / "uv" / "tools" / "vanguard-harness",
                             latest="v0.99.0")
    assert plan["mode"] == "package"
    assert plan["argv"] == ["uv", "tool", "upgrade", "vanguard-harness"]


def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def test_checkout_update_requires_clean_tree_and_fast_forwards(tmp_path):
    repo = tmp_path / "checkout"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    (repo / "file.txt").write_text("one", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "init")
    clean = build_update_plan(root=repo)
    assert clean["mode"] == "checkout"
    assert clean["automatic"] is True
    assert clean["argv"] == ["git", "-C", str(repo.resolve()), "pull", "--ff-only"]

    (repo / "file.txt").write_text("changed", encoding="utf-8")
    dirty = run_update(current="0.12.2", root=repo, fetch=lambda *_: {"tag_name": "v0.99.0"})
    assert dirty["status"] == "manual"
    assert dirty["updated"] is False
    assert dirty["plan"]["automatic"] is False
    assert "git pull --ff-only" in dirty["plan"]["instructions"][0]


def test_cli_update_check_prints_json(monkeypatch, capsys):
    monkeypatch.setattr(update, "check_for_update", lambda **kwargs: {
        "current": "0.12.2", "latest": "v0.13.0", "status": "update-available",
        "repository": "whereisnomu/vanguard-harness", "url": "https://example.invalid",
        "error": None,
    })
    assert cli.main(["update", "--check"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "update-available"
    args = cli.parser().parse_args(["update", "--check", "--repository", "owner/name"])
    assert args.command == "update" and args.check is True and args.repository == "owner/name"
