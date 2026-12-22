"""Rehearse SQLite SQL migrations on an in-memory copy of a read-only database."""

import hashlib
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

MAX_DATABASE_BYTES = 64 * 1024 * 1024
MAX_ROWS = 100_000
MAX_SQL_BYTES = 1024 * 1024


def _authorize(action, first, second, _database, _trigger):
    if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH,
                  sqlite3.SQLITE_CREATE_VTABLE, sqlite3.SQLITE_DROP_VTABLE):
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_PRAGMA and (first or "").lower() != "user_version":
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_FUNCTION and (second or "").lower() in {
        "load_extension", "readfile", "writefile", "fts3_tokenizer",
    }:
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def _quoted(name):
    return '"' + name.replace('"', '""') + '"'


def _snapshot(db):
    schema = db.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_schema ORDER BY type, name"
    ).fetchall()
    if any(sql and sql.lstrip().upper().startswith("CREATE VIRTUAL TABLE")
           for _, _, _, sql in schema):
        raise ValueError("Virtual tables are not supported in migration rehearsal")
    tables = [name for kind, name, _, _ in schema
              if kind == "table" and (not name.startswith("sqlite_") or name == "sqlite_sequence")]
    data = {}
    count = 0
    for table in tables:
        hashes = []
        for row in db.execute(f"SELECT * FROM {_quoted(table)}"):
            count += 1
            if count > MAX_ROWS:
                raise ValueError("Migration snapshot row limit exceeded")
            values = [("blob", value.hex()) if isinstance(value, bytes)
                      else (type(value).__name__, value) for value in row]
            hashes.append(hashlib.sha256(json.dumps(values, ensure_ascii=True).encode()).hexdigest())
        data[table] = sorted(hashes)
    if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ValueError("Migration snapshot has foreign key violations")
    version = db.execute("PRAGMA user_version").fetchone()[0]
    return {"schema": schema, "data": data, "user_version": version}


def rehearse(database, up_sql, down_sql):
    for sql in (up_sql, down_sql):
        if not isinstance(sql, str) or not sql.strip() or len(sql.encode()) > MAX_SQL_BYTES:
            raise ValueError("Migration SQL must be nonempty and within the size limit")
    path = Path(database).resolve(strict=True)
    if not path.is_file():
        raise ValueError("Migration source must be a SQLite file")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as source:
        page_size = source.execute("PRAGMA page_size").fetchone()[0]
        pages = source.execute("PRAGMA page_count").fetchone()[0]
        if pages * page_size > MAX_DATABASE_BYTES:
            raise ValueError("Migration source exceeds size limit")
        db = sqlite3.connect(":memory:")
        try:
            deadline = time.monotonic() + 15

            def progress(*_args):
                if time.monotonic() > deadline:
                    raise ValueError("Migration backup timed out")

            source.backup(db, pages=128, progress=progress, sleep=0.05)
            if db.execute("PRAGMA page_count").fetchone()[0] * page_size > MAX_DATABASE_BYTES:
                raise ValueError("Migration source exceeds size limit")
            db.execute(f"PRAGMA max_page_count={MAX_DATABASE_BYTES // page_size}")
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 8 * 1024 * 1024)
            db.execute("PRAGMA temp_store=MEMORY")
            db.execute("PRAGMA foreign_keys=ON")
            before = _snapshot(db)
            stages = []
            for label, sql in (("up", up_sql), ("down", down_sql)):
                deadline = time.monotonic() + 15
                db.set_authorizer(_authorize)
                db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
                try:
                    db.executescript(sql)
                    if db.in_transaction:
                        raise ValueError(f"Migration {label} left an open transaction")
                except sqlite3.Error as exc:
                    raise ValueError(f"Migration {label} failed: {exc}") from exc
                finally:
                    db.set_authorizer(None)
                    db.set_progress_handler(None, 0)
                stages.append(_snapshot(db))
            after_up, after_down = stages
            matches = before == after_down
            return {"schema_version": 1, "passed": matches, "rollback_matches": matches,
                    "forward_changed": before != after_up,
                    "schema_restored": before["schema"] == after_down["schema"],
                    "data_restored": before["data"] == after_down["data"],
                    "user_version_restored": before["user_version"] == after_down["user_version"],
                    "note": "Compares logical schema and row multisets on a copy; application behavior needs tests."}
        finally:
            db.close()
