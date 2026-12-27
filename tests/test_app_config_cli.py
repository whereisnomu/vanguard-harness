import json

from vanguard.cli import main


def test_app_config_inspect_reports_pinned_target_and_value(tmp_path, capsys):
    user = tmp_path / "User"
    user.mkdir()
    (user / "settings.json").write_text('{"editor.tabSize":2}\n', encoding="utf-8")

    code = main(["app-config", "inspect", "--run-root", str(tmp_path),
                 "--adapter", "vscode-settings"])

    assert code == 0
    result = json.loads(capsys.readouterr().out)
    assert result["target"] == str((user / "settings.json").resolve())
    assert result["value"] == 2


def test_app_config_apply_verify_and_conflict_rollback_are_json(tmp_path, capsys):
    user = tmp_path / "User"
    user.mkdir()
    settings = user / "settings.json"
    settings.write_text('{"editor.tabSize":2}\n', encoding="utf-8")
    common = ["--run-root", str(tmp_path), "--adapter", "vscode-settings"]

    assert main(["app-config", "apply", *common, "--operation-id", "op-1", "--value", "4"]) == 0
    applied = json.loads(capsys.readouterr().out)
    assert applied["status"] == "applied"
    assert applied["before"] == 2 and applied["intent"] == 4 and applied["after"] == 4

    assert main(["app-config", "verify", *common, "--operation-id", "op-1"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "verified"
    settings.write_text('{"editor.tabSize":6}\n', encoding="utf-8")
    assert main(["app-config", "rollback", *common, "--operation-id", "op-1"]) == 1
    conflict = json.loads(capsys.readouterr().out)
    assert conflict["status"] == "conflict"
    assert settings.read_text(encoding="utf-8").find("6") >= 0
