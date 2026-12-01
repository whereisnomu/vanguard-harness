from vanguard.app_runtime import AppRuntime


def test_missing_controller_observation_is_blocked_live(tmp_path):
    result = AppRuntime.vscode_ui_gate(tmp_path, observation=None)
    assert result["status"] == "blocked-live"
    assert result["verdict"] == "blocked"
    assert "controller UI observation" in result["reason"]


def test_settings_file_value_cannot_stand_in_for_controller_ui_observation(tmp_path):
    (tmp_path / "settings.json").write_text('{"editor.tabSize":4}', encoding="utf-8")
    result = AppRuntime.vscode_ui_gate(tmp_path, observation=None)
    assert result["verdict"] != "pass"
