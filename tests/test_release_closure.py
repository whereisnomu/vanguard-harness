"""Tests for release-closure tools and helpers."""

import json
import re
import tomllib
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import smoke_install  # noqa: E402


def _wheel(path, version="1.2.3"):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("vanguard_harness-1.2.3.dist-info/METADATA",
                         f"Metadata-Version: 2.1\nName: vanguard-harness\nVersion: {version}\n")
    return path


def test_wheel_version_reads_metadata(tmp_path):
    wheel = _wheel(tmp_path / "sample.whl", "4.5.6")
    assert smoke_install.wheel_version(wheel) == "4.5.6"


def test_wheel_version_rejects_a_wheel_without_metadata(tmp_path):
    wheel = tmp_path / "empty.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("vanguard/__init__.py", "")
    with pytest.raises(smoke_install.SmokeError, match="METADATA"):
        smoke_install.wheel_version(wheel)


def test_isolated_environment_redirects_user_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", str(ROOT / "src"))
    monkeypatch.setenv("VANGUARD_CONFIG", str(tmp_path / "outside.toml"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "real-home"))
    env = smoke_install._isolated_env(tmp_path)
    assert "PYTHONPATH" not in env
    assert "VANGUARD_CONFIG" not in env
    assert env["VANGUARD_HOME"].startswith(str(tmp_path))
    assert env["HOME"] == env["USERPROFILE"]
    assert env["PYTHONIOENCODING"] == "utf-8"
    assert str(tmp_path / "real-home") not in env["USERPROFILE"]


def test_smoke_rejects_a_missing_wheel(tmp_path):
    result = smoke_install.main(["--wheel", str(tmp_path / "missing.whl")])
    assert result == 1


def test_smoke_report_is_json_ready(tmp_path):
    # The failure path prints machine-readable JSON and keeps the real profile untouched.
    import io
    from contextlib import redirect_stdout

    output = io.StringIO()
    with redirect_stdout(output):
        assert smoke_install.main(["--wheel", str(tmp_path / "missing.whl")]) == 1
    report = json.loads(output.getvalue())
    assert report["ok"] is False
    assert "not found" in report["error"]


def test_smoke_report_supports_legacy_windows_console(monkeypatch):
    import io
    from contextlib import redirect_stdout

    monkeypatch.setattr(smoke_install, "smoke", lambda *args, **kwargs: {"ok": True, "path": "Путь"})
    buffer = io.BytesIO()
    output = io.TextIOWrapper(buffer, encoding="cp1252")
    with redirect_stdout(output):
        assert smoke_install.main(["--wheel", "unused.whl"]) == 0
    output.flush()
    assert json.loads(buffer.getvalue())["path"] == "Путь"


def test_verify_workflow_runs_release_checks_on_windows_and_linux():
    workflow = (ROOT / ".github" / "workflows" / "verify.yml").read_text(encoding="utf-8")
    assert "windows-latest" in workflow
    assert "ubuntu-latest" in workflow
    assert "uv sync --locked" in workflow
    extras = set(re.findall(r"--extra ([a-z0-9-]+)", workflow))
    declared = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["optional-dependencies"]
    assert {"dev", "clients", "honcho", "web-search"} <= extras
    assert extras <= declared.keys()
    assert "uv run --no-sync ruff check src tests tools" in workflow
    assert "uv run --no-sync pytest -q" in workflow
    assert "tools/verify_release.py --wheel" in workflow
    assert "tools/smoke_install.py --wheel" in workflow
    assert "secrets." not in workflow
