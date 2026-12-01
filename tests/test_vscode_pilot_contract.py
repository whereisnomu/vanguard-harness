import io
import json

import pytest

from vanguard.app_runtime import AppRuntime
from vanguard.artifacts import ArtifactCollector
from tools.check_vscode_outcomes import (
    _read_controller_observation,
    _pilot_root,
    build_launch_argv,
    run_pilot,
)


PNG = b"\x89PNG\r\n\x1a\ncontroller-ui"


def _observation(run_root, *, phase="apply", size=4, screenshot=None):
    screenshot = screenshot or run_root / f"{phase}.png"
    return {
        "observed": True,
        "source": "controller-cua",
        "phase": phase,
        "expected_tab_size": size,
        "effective_tab_size": size,
        "status_bar_text": f"Spaces: {size}",
        "window_title": "test.txt - Visual Studio Code",
        "artifact": ArtifactCollector(run_root).collect(
            PNG, name=f"{phase}.png", media_type="image/png", collector="controller-ui",
        ),
    }


def test_missing_controller_observation_is_blocked_live(tmp_path):
    result = AppRuntime.vscode_ui_gate(tmp_path, observation=None)
    assert result["status"] == "blocked-live"
    assert result["verdict"] == "blocked"
    assert "controller UI observation" in result["reason"]


def test_settings_file_value_cannot_stand_in_for_controller_ui_observation(tmp_path):
    (tmp_path / "settings.json").write_text('{"editor.tabSize":4}', encoding="utf-8")
    result = AppRuntime.vscode_ui_gate(tmp_path, observation=None)
    assert result["verdict"] != "pass"


def test_unstructured_worker_self_report_cannot_pass_ui_gate(tmp_path):
    result = AppRuntime.vscode_ui_gate(tmp_path, observation={"observed": True})
    assert result["status"] == "blocked-live"
    assert result["verdict"] == "blocked"


def test_controller_ui_gate_requires_matching_status_and_checked_png(tmp_path):
    (tmp_path / "artifacts").mkdir()
    observation = _observation(tmp_path, phase="apply", size=4)

    result = AppRuntime.vscode_ui_gate(tmp_path, observation=observation)
    assert result["status"] == "observed"
    assert result["verdict"] == "pass"
    assert result["observation"]["artifact"]["media_type"] == "image/png"

    wrong_status = {**observation, "status_bar_text": "Spaces: 2"}
    assert AppRuntime.vscode_ui_gate(tmp_path, observation=wrong_status)["verdict"] == "blocked"

    broken_pointer = {**observation, "artifact": {**observation["artifact"], "sha256": "0" * 64}}
    assert AppRuntime.vscode_ui_gate(tmp_path, observation=broken_pointer)["verdict"] == "blocked"


def test_controller_ui_observation_is_bound_to_phase_value_and_run_local_png(tmp_path):
    (tmp_path / "ui-input").mkdir()
    (tmp_path / "ui-input" / "apply.png").write_bytes(PNG)
    raw = json.dumps({
        "phase": "apply",
        "observed": True,
        "effective_tab_size": 4,
        "status_bar_text": "Spaces: 4",
        "window_title": "test.txt - Visual Studio Code",
        "screenshot": str(tmp_path / "ui-input" / "apply.png"),
    })

    observation, pointer, image = _read_controller_observation(
        io.StringIO(raw + "\n"), phase="apply", expected=4, run_root=tmp_path,
    )
    assert observation["source"] == "controller-cua"
    assert pointer["media_type"] == "image/png"
    assert image == PNG
    assert AppRuntime.vscode_ui_gate(tmp_path, observation=observation)["verdict"] == "pass"

    wrong_phase = raw.replace('"phase": "apply"', '"phase": "rollback"')
    with pytest.raises(ValueError, match="another phase"):
        _read_controller_observation(
            io.StringIO(wrong_phase + "\n"), phase="apply", expected=4, run_root=tmp_path,
        )


def test_screenshot_outside_disposable_run_root_is_rejected(tmp_path):
    (tmp_path / "ui-input").mkdir()
    outside = tmp_path.parent / "outside.png"
    outside.write_bytes(PNG)
    raw = json.dumps({
        "phase": "apply",
        "observed": True,
        "effective_tab_size": 4,
        "status_bar_text": "Spaces: 4",
        "window_title": "test.txt - Visual Studio Code",
        "screenshot": str(outside),
    })

    with pytest.raises(ValueError, match="inside the disposable run root"):
        _read_controller_observation(
            io.StringIO(raw + "\n"), phase="apply", expected=4, run_root=tmp_path,
        )


def test_live_launch_argv_never_uses_version_probe_or_main_profile(tmp_path):
    code = tmp_path / "Code.exe"
    user_data = tmp_path / "run" / "user-data"
    extensions = tmp_path / "run" / "extensions"
    document = tmp_path / "run" / "test.txt"

    argv = build_launch_argv(code, user_data, extensions, document)

    assert argv == [
        str(code), f"--user-data-dir={user_data}", f"--extensions-dir={extensions}",
        "--new-window", str(document),
    ]
    assert "--version" not in argv


def test_live_pilot_refuses_nonempty_run_root_without_launching_code(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    runs = repo / ".vanguard" / "runs"
    runs.mkdir(parents=True)
    pilot = runs / "pilot"
    pilot.mkdir()
    sentinel = pilot / "keep.json"
    sentinel.write_text('{"keep":true}', encoding="utf-8")
    code = tmp_path / "Code.exe"
    code.write_bytes(b"not launched")
    primary = tmp_path / "primary-settings.json"
    primary.write_text("{}", encoding="utf-8")
    launched = []

    def forbidden_launcher(*args, **kwargs):
        launched.append((args, kwargs))
        raise AssertionError("Code.exe must not launch for an existing run root")

    monkeypatch.setattr("tools.check_vscode_outcomes._file_product_version", lambda _: "1.148.0")
    with pytest.raises(FileExistsError, match="not empty"):
        run_pilot(pilot, code, repo_root=repo, primary_settings=primary,
                  launcher=forbidden_launcher, sleeper=lambda _: None)

    assert launched == []
    assert sentinel.read_text(encoding="utf-8") == '{"keep":true}'


def test_pilot_root_requires_direct_child_of_vanguard_runs(tmp_path):
    repo = tmp_path / "repo"
    runs = repo / ".vanguard" / "runs"
    runs.mkdir(parents=True)
    outside = repo / "other" / "pilot"

    with pytest.raises(ValueError, match="direct child"):
        _pilot_root(outside, repo)
