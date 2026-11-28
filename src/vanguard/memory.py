"""Local verified-result memory; Honcho synchronization is an explicit operation."""

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def _cue_tokens(value):
    return set(re.findall(r"[\w-]+", value.casefold(), flags=re.UNICODE))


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
        # Keep exact substring retrieval, then allow order-independent contextual cues.
        # Matching is deterministic and remains project-scoped; it is not semantic search.
        with self.connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT * FROM facts WHERE project=? ORDER BY created DESC", (project,))
            query_folded = query.casefold()
            query_tokens = _cue_tokens(query)
            matches = []
            for position, row in enumerate(rows):
                content = row["content"]
                if not query:
                    score = 1
                elif query_folded in content.casefold():
                    score = 2
                elif query_tokens and query_tokens.issubset(_cue_tokens(content)):
                    score = 1
                else:
                    continue
                matches.append((score, position, dict(row)))
            matches.sort(key=lambda item: (-item[0], item[1]))
            return [item[2] for item in matches[:limit]]

    def export(self, project, path):
        rows = self.search(project, limit=100)
        Path(path).write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        return len(rows)
