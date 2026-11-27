"""Local verified-result memory; Honcho synchronization is an explicit operation."""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


class Memory:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS facts (id TEXT PRIMARY KEY, project TEXT, "
                       "kind TEXT, content TEXT, evidence TEXT, created TEXT)")

    def connect(self):
        return sqlite3.connect(self.path, timeout=30)

    def put(self, key, project, content, evidence, kind="verified-result"):
        if not evidence:
            raise ValueError("Memory requires an evidence pointer")
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO facts VALUES (?,?,?,?,?,?)",
                       (key, project, kind, content[:8000], evidence,
                        datetime.now(timezone.utc).isoformat()))

    def search(self, project, query="", limit=5):
        # Literal substring, not user-controlled SQL or LIKE wildcard semantics.
        with self.connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT * FROM facts WHERE project=? AND instr(lower(content),lower(?))>0 "
                              "ORDER BY created DESC LIMIT ?", (project, query, limit))
            return [dict(r) for r in rows]

    def export(self, project, path):
        rows = self.search(project, limit=100)
        Path(path).write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        return len(rows)
