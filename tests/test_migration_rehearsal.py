import sqlite3

import pytest

from vanguard.migration_rehearsal import rehearse


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "source.sqlite"
    with sqlite3.connect(path) as db:
        db.executescript("CREATE TABLE item(id INTEGER PRIMARY KEY, name TEXT);"
                         "INSERT INTO item VALUES(1, 'original');")
    return path


def test_rehearsal_checks_schema_and_data_without_modifying_source(database):
    before = database.read_bytes()
    result = rehearse(database, "ALTER TABLE item ADD COLUMN note TEXT;",
                      "ALTER TABLE item DROP COLUMN note;")
    assert result["passed"] is True
    assert database.read_bytes() == before
    assert result["rollback_matches"] is True


def test_data_loss_is_reported(database):
    result = rehearse(database, "DELETE FROM item;", "SELECT 1;")
    assert result["passed"] is False
    assert result["rollback_matches"] is False


def test_external_database_and_unsafe_pragma_are_denied(database, tmp_path):
    target = tmp_path / "outside.sqlite"
    with pytest.raises(ValueError, match="(?i)migration"):
        rehearse(database, f"ATTACH DATABASE '{target.as_posix()}' AS other;", "SELECT 1;")
    assert not target.exists()
    with pytest.raises(ValueError, match="(?i)migration"):
        rehearse(database, "PRAGMA writable_schema=ON;", "SELECT 1;")


def test_missing_source_is_not_created(tmp_path):
    path = tmp_path / "missing.sqlite"
    with pytest.raises((ValueError, OSError)):
        rehearse(path, "SELECT 1;", "SELECT 1;")
    assert not path.exists()


def test_cli_exit_code_for_failed_rollback(database, tmp_path, capsys):
    import json

    from vanguard.cli import main

    up, down = tmp_path / "up.sql", tmp_path / "down.sql"
    up.write_text("DELETE FROM item;", encoding="utf-8")
    down.write_text("SELECT 1;", encoding="utf-8")
    code = main(["migration-rehearsal", "--database", str(database), "--up", str(up), "--down", str(down)])
    assert code == 1
    assert json.loads(capsys.readouterr().out)["rollback_matches"] is False
