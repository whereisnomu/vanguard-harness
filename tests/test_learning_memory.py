import sqlite3
from contextlib import closing

import pytest

from vanguard.memory import Memory


def test_search_prioritizes_phrase_then_matches_all_whole_cues_in_any_order(tmp_path):
    memory = Memory(tmp_path / "memory.sqlite3")
    memory.put("phrase", "project", "Route review completed", "evidence/phrase")
    memory.put("fallback", "project", "Review the updated route", "evidence/fallback")
    memory.put("partial", "project", "Review the router", "evidence/partial")
    memory.put("other", "other-project", "Route review", "evidence/other")

    facts = memory.search("project", "ROUTE REVIEW")
    assert [(fact["id"], fact["evidence"]) for fact in facts] == [
        ("phrase", "evidence/phrase"),
        ("fallback", "evidence/fallback"),
    ]
    assert memory.search("project", "ROUTE REVIEW", limit=1) == facts[:1]
    assert memory.search("project", "ROUTE REVIEW", limit=0) == []


def test_search_excludes_legacy_rows_without_evidence(tmp_path):
    path = tmp_path / "memory.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE facts (id TEXT PRIMARY KEY, project TEXT, kind TEXT, content TEXT, "
                   "evidence TEXT, created TEXT)")
        db.execute("INSERT INTO facts VALUES (?, ?, ?, ?, ?, ?)",
                   ("legacy", "project", "verified-result", "Route review", "", "2025-01-01"))

    memory = Memory(path)
    with pytest.raises(ValueError, match="requires an evidence pointer"):
        memory.put("invalid", "project", "Route review", "")
    memory.put("verified", "project", "Review the route", "evidence/verified")

    assert [fact["id"] for fact in memory.search("project", "route review")] == ["verified"]


def test_automatic_recall_requires_all_cues_when_explicit_search_can_find_partial(tmp_path):
    memory = Memory(tmp_path / "memory.sqlite3")
    memory.put("a", "project", "database migration rollback procedure", "evidence/a")
    assert memory.recall("project", "rollback migration unknown")["facts"] == []
    assert [fact["id"] for fact in memory.search("project", "rollback migration unknown")] == ["a"]
