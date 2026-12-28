"""Local verified-result memory; Honcho synchronization is an explicit operation."""

import json
import math
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .honcho_memory import HonchoTransport, RetryableDelivery, destination, fact_reference, identity

_CREDENTIAL = re.compile(
    r"""(\b(?:api[_ -]?key|access[_ -]?token|password|secret)["']?\s*[:=]\s*|\bBearer\s+)"""
    r"""(?:"[^"\r\n]*"|'[^'\r\n]*'|[^\s,;]+)""",
    re.IGNORECASE,
)
_PRIVATE_KEY = re.compile(r"-----BEGIN [^\r\n]*PRIVATE KEY-----.*?(?:-----END [^\r\n]*PRIVATE KEY-----|\Z)",
                          re.DOTALL)


def _cue_tokens(value):
    return set(re.findall(r"[\w-]+", value.casefold(), flags=re.UNICODE))


def _fuse_rankings(semantic, lexical, limit):
    """Combine verified references using reciprocal rank fusion."""
    scores = {}
    rows = {}
    for ranking, weight in ((semantic, 2), (lexical, 1)):
        for rank, row in enumerate(ranking, 1):
            key = row["id"]
            rows[key] = row
            scores[key] = scores.get(key, 0) + weight / (60 + rank)
    return [rows[key] for key in sorted(scores, key=lambda key: -scores[key])[:limit]]


class Memory:
    def __init__(self, path, settings=None, *, transport_factory=HonchoTransport, readonly=False):
        self.path = Path(path)
        self.settings = settings or {}
        self.backend = self.settings.get("backend", "sqlite")
        self.transport_factory = transport_factory
        self.readonly = readonly
        if self.backend not in ("sqlite", "honcho"):
            raise ValueError("memory.backend must be sqlite or honcho")
        if readonly:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            schema = ("(id TEXT, project TEXT, kind TEXT, content TEXT, evidence TEXT, "
                      "created TEXT, PRIMARY KEY(project, id))")
            columns = db.execute("PRAGMA table_info(facts)").fetchall()
            if not columns:
                db.execute(f"CREATE TABLE facts {schema}")
            elif not next(column[5] for column in columns if column[1] == "project"):
                db.execute("ALTER TABLE facts RENAME TO legacy_facts")
                db.execute(f"CREATE TABLE facts {schema}")
                db.execute("INSERT INTO facts SELECT id, project, kind, content, evidence, created "
                           "FROM legacy_facts")
                db.execute("DROP TABLE legacy_facts")
            if self.backend == "honcho":
                db.execute("CREATE TABLE IF NOT EXISTS semantic_cache ("
                           "target TEXT, query TEXT, refs TEXT, PRIMARY KEY(target, query))")
                db.execute("CREATE TABLE IF NOT EXISTS semantic_health ("
                           "target TEXT PRIMARY KEY, status TEXT)")
                db.execute("CREATE TABLE IF NOT EXISTS memory_outbox ("
                           "id TEXT PRIMARY KEY, project TEXT, target TEXT, fact_key TEXT, "
                           "fact_id TEXT, evidence_id TEXT, content TEXT, state TEXT, attempts INTEGER)")
                db.execute("CREATE INDEX IF NOT EXISTS memory_outbox_project "
                           "ON memory_outbox(project, target, state)")

    def connect(self):
        if self.readonly:
            return sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
        return sqlite3.connect(self.path, timeout=30)

    def put(self, key, project, content, evidence, kind="verified-result", *, export_content=None):
        if kind == "verified-learning" or str(key).startswith("learning-v1:"):
            raise ValueError("Verified learning requires an approved proposal")
        if not evidence:
            raise ValueError("Memory requires an evidence pointer")
        content = content[:8000]
        entry = None
        if export_content is not None:
            if not isinstance(export_content, str) or not export_content.strip():
                raise ValueError("Provide nonempty reviewed export_content")
            entry = self._outbox_entry(project, self._target(project), key,
                                       content, evidence, export_content)
        with closing(self.connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO facts VALUES (?,?,?,?,?,?)",
                       (key, project, kind, content, evidence,
                        datetime.now(timezone.utc).isoformat()))
            if entry is not None:
                self._queue(db, entry)

    def store_verified_learning(self, learning_root, repo, revision):
        from .learning_proposals import load_approved_failure
        proposal = load_approved_failure(learning_root, repo, revision)
        project = str(Path(repo).resolve())
        key = "learning-v1:" + revision
        evidence = json.dumps({"learning_root": str(Path(learning_root).resolve()),
                               "proposal_sha256": revision}, sort_keys=True)
        with closing(self.connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO facts VALUES (?,?,?,?,?,?)",
                       (key, project, "verified-learning", proposal["lesson"], evidence,
                        datetime.now(timezone.utc).isoformat()))

    def recall_verified_learning(self, project, spec_sha256):
        """Return approved lessons only while their evidence and specification still match."""
        from .learning_proposals import load_approved_failure
        if not self.path.is_file():
            return []
        project = str(Path(project).resolve())
        with closing(self.connect()) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT * FROM facts WHERE project=? AND kind='verified-learning' "
                              "ORDER BY created DESC, id", (project,)).fetchall()
        valid = []
        for row in rows:
            try:
                evidence = json.loads(row["evidence"])
                revision = evidence["proposal_sha256"]
                if row["id"] != "learning-v1:" + revision:
                    continue
                proposal = load_approved_failure(evidence["learning_root"], project, revision)
                if proposal["spec_sha256"] != spec_sha256 or row["content"] != proposal["lesson"]:
                    continue
            except (ValueError, KeyError, TypeError, OSError, sqlite3.Error):
                continue
            valid.append(dict(row))
        return valid

    def search(self, project, query="", limit=5):
        facts = self.recall(project, query, limit)["facts"]
        # Explicit searches may find partial matches when no complete cue matches.
        # Automatic recall keeps its stricter matching rules.
        if not facts and self.backend == "sqlite" and limit > 0 and len(_cue_tokens(query)) >= 3:
            return self._local_search(project, query, limit, partial=True)
        return facts

    def _local_search(self, project, query="", limit=5, *, partial=False):
        # BM25 over this project's corpus keeps document frequencies project-local.
        with closing(self.connect()) as db, db:
            db.row_factory = sqlite3.Row
            rows = [dict(row) for row in db.execute(
                "SELECT * FROM facts WHERE project=? AND evidence <> '' AND kind <> 'verified-learning' "
                "ORDER BY created DESC, id", (project,))]
        if not query.strip():
            return rows[:limit]
        terms = _cue_tokens(query)
        if not rows or not terms:
            return []
        from collections import Counter
        documents = [Counter(re.findall(r"[\w-]+", row["content"].casefold())) for row in rows]
        lengths = [sum(document.values()) for document in documents]
        average = sum(lengths) / len(lengths) or 1
        frequency = {term: sum(term in document for document in documents) for term in terms}
        ranked = []
        for position, (row, document, length) in enumerate(zip(rows, documents, lengths)):
            if not terms.issubset(document) and not (partial and len(terms.intersection(document)) >= 2):
                continue
            score = 0.0
            for term in sorted(terms):
                count = document[term]
                if count:
                    inverse = math.log(1 + (len(rows) - frequency[term] + 0.5) / (frequency[term] + 0.5))
                    score += inverse * count * 2.2 / (count + 1.2 * (0.25 + 0.75 * length / average))
            if score:
                ranked.append((query.casefold() in row["content"].casefold(), score, position, row))
        ranked.sort(key=lambda item: (not item[0], -item[1], item[2]))
        return [item[3] for item in ranked[:limit]]

    def export(self, project, path):
        rows = self._local_search(project, limit=100)
        Path(path).write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        return len(rows)

    def _redact(self, content, *local_values):
        markers = self.settings.get("honcho_redact", [])
        if not isinstance(markers, list) or any(not isinstance(marker, str) or not marker for marker in markers):
            raise ValueError("memory.honcho_redact must be a list of nonempty strings")
        content = _PRIVATE_KEY.sub("[redacted]", content)
        content = _CREDENTIAL.sub(r"\1[redacted]", content)
        literals = [*markers, *local_values]
        if literals:
            pattern = "|".join(re.escape(marker) for marker in sorted(literals, key=len, reverse=True))
            content = re.sub(pattern, "[redacted]", content, flags=re.IGNORECASE)
        return content

    def _target(self, project):
        if self.backend != "honcho":
            raise ValueError("Set memory.backend to honcho to configure a delivery target")
        return destination(self.settings, project)[2]

    def migrate(self, project, selection, *, dry_run=False):
        target = self._target(project)
        if not isinstance(selection, list):
            raise ValueError("Expected a JSON array of reviewed export entries")
        if not selection:
            return {"dry_run": dry_run, "actions": []}
        if not self.path.is_file():
            raise ValueError("The local fact ledger does not exist")
        actions, seen = [], set()
        with closing(self.connect()) as db, db:
            db.execute("BEGIN" if dry_run else "BEGIN IMMEDIATE")
            outbox_exists = self._has_table(db, "memory_outbox")
            for item in selection:
                if not isinstance(item, dict) or item.get("project") != project:
                    raise ValueError("Every export entry must belong to the current project")
                key, snippet = item.get("id"), item.get("export_content")
                if not isinstance(key, str) or key in seen or not isinstance(snippet, str) or not snippet.strip():
                    raise ValueError("Provide a unique fact ID and reviewed export_content for each entry")
                seen.add(key)
                fact = db.execute("SELECT content, evidence FROM facts WHERE project=? AND id=? "
                                  "AND kind <> 'verified-learning'",
                                  (project, key)).fetchone()
                if not fact or not fact[1]:
                    raise ValueError("Export entry has no matching local evidence-backed fact")
                entry = self._outbox_entry(project, target, key, *fact, snippet)
                state = None
                if outbox_exists:
                    state = db.execute("SELECT state, content FROM memory_outbox WHERE id=?",
                                       (entry[0],)).fetchone()
                if state is None:
                    action = "queue"
                elif state[0] == "superseded" or (state[0] == "pending" and state[1] != entry[6]):
                    action = "update"
                else:
                    action = "skip"
                if not dry_run:
                    self._queue(db, entry)
                actions.append({"id": entry[0], "action": action})
        return {"dry_run": dry_run, "actions": actions}

    def _outbox_entry(self, project, target, key, content, evidence, snippet):
        fact_id, evidence_id = fact_reference(project, key, content, evidence)
        local_values = (evidence, project) if Path(project).is_absolute() else (evidence,)
        return (identity("delivery", target, fact_id, evidence_id), project, target, key,
                fact_id, evidence_id, self._redact(snippet.strip(), *local_values)[:8000])

    @staticmethod
    def _queue(db, entry):
        db.execute("INSERT INTO memory_outbox VALUES (?,?,?,?,?,?,?,'pending',0) "
                   "ON CONFLICT(id) DO UPDATE SET content=excluded.content, state='pending' "
                   "WHERE state IN ('pending', 'superseded')", entry)

    @staticmethod
    def _has_table(db, name):
        return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()

    def _deliveries(self, project, target, states):
        if not self.path.is_file():
            return []
        with closing(self.connect()) as db, db:
            db.row_factory = sqlite3.Row
            if not self._has_table(db, "memory_outbox"):
                return []
            slots = ", ".join("?" for _ in states)
            return db.execute(f"SELECT * FROM memory_outbox WHERE project=? AND target=? "
                              f"AND state IN ({slots}) ORDER BY rowid",
                              (project, target, *states)).fetchall()

    def flush(self, project, *, dry_run=False):
        if dry_run:
            actions = self._preview_flush(project)
        else:
            transport = self._delivery_transport(project)
            actions = self._send(project, transport, "pending")
        return {"dry_run": dry_run, "actions": actions}

    def _preview_flush(self, project):
        if self.backend == "sqlite" or not self.path.is_file():
            return []
        rows = self._deliveries(project, self._target(project), ("pending",))
        with closing(self.connect()) as db, db:
            return [{"id": row["id"], "action": "send" if self._current_fact(db, row) else "skip"}
                    for row in rows]

    def retry(self, project):
        transport = self._delivery_transport(project)
        rows = self._deliveries(project, transport.target, ("uncertain",))
        pending = {row["id"]: self._metadata(row) for row in rows}
        confirmed = set()
        if pending:
            try:
                confirmed = transport.confirmed(pending)
            except Exception:
                # Failed or partial reconciliation provides no permission to resend.
                pass
        actions = []
        for key in pending:
            state = "sent" if key in confirmed else "uncertain"
            if state == "sent":
                self._delivery_state(key, state)
            actions.append({"id": key, "action": "reconcile", "state": state})
        actions.extend(self._send(project, transport, "retryable"))
        return {"actions": actions}

    def _delivery_transport(self, project):
        self._target(project)
        return self.transport_factory(self.settings, project)

    @staticmethod
    def _metadata(row):
        return {"delivery_id": row["id"], "fact_id": row["fact_id"], "evidence_id": row["evidence_id"]}

    def _send(self, project, transport, queued_state):
        actions = []
        for row in self._deliveries(project, transport.target, (queued_state,)):
            key = row["id"]
            with closing(self.connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                db.row_factory = sqlite3.Row
                row = db.execute("SELECT * FROM memory_outbox WHERE id=? AND state=?",
                                 (key, queued_state)).fetchone()
                if row is None:
                    continue
                if not self._current_fact(db, row):
                    db.execute("UPDATE memory_outbox SET state='superseded' WHERE id=?", (key,))
                    actions.append({"id": key, "action": "skip", "state": "superseded"})
                    continue
                content = self._redact(row["content"])[:8000]
                db.execute("UPDATE memory_outbox SET state='uncertain', attempts=attempts+1 WHERE id=?",
                           (key,))
            # Persist the conservative state before the network call, including process termination.
            try:
                transport.send(content, self._metadata(row))
            except RetryableDelivery:
                state = "retryable"
            except Exception:
                state = "uncertain"
            else:
                state = "sent"
            if state != "uncertain":
                self._delivery_state(key, state)
            actions.append({"id": key, "action": "send", "state": state})
        return actions

    @staticmethod
    def _current_fact(db, row):
        fact = db.execute("SELECT content, evidence FROM facts WHERE project=? AND id=?",
                          (row["project"], row["fact_key"])).fetchone()
        return (fact and fact[1] and
                fact_reference(row["project"], row["fact_key"], *fact) ==
                (row["fact_id"], row["evidence_id"]))

    def _delivery_state(self, key, state):
        with closing(self.connect()) as db, db:
            db.execute("UPDATE memory_outbox SET state=? WHERE id=? AND state='uncertain'", (state, key))

    def status(self, project):
        target = None
        source, status = "sqlite", "ok"
        if self.backend == "honcho":
            status = "degraded"
            try:
                target = self._target(project)
            except ValueError:
                pass
            else:
                if os.environ.get(self.settings["honcho_key_env"]):
                    source, status = "honcho", "unprobed"
        counts = dict.fromkeys(("pending", "retryable", "uncertain", "sent", "superseded"), 0)
        if target and self.path.is_file():
            with closing(self.connect()) as db, db:
                if self._has_table(db, "memory_outbox"):
                    counts.update(db.execute("SELECT state, count(*) FROM memory_outbox "
                                             "WHERE project=? AND target=? GROUP BY state",
                                             (project, target)))
                if source == "honcho" and self._has_table(db, "semantic_health"):
                    last = db.execute("SELECT status FROM semantic_health WHERE target=?", (target,)).fetchone()
                    if last:
                        status = last[0]
                        if status == "degraded":
                            source = "sqlite"
        return {"backend": self.backend, "source": source, "status": status, "delivery": counts}

    def recall(self, project, query="", limit=5):
        status = "ok"
        if self.backend == "honcho":
            try:
                transport = self.transport_factory(self.settings, project)
            except ValueError:
                status = "degraded"
            else:
                if query.strip() and limit > 0:
                    return self._semantic_recall(transport, project, query, limit)
        return {"status": status, "source": "sqlite", "facts": self._local_search(project, query, limit)}

    def _semantic_recall(self, transport, project, query, limit):
        remote_limit = min(max(limit, 20), 100)
        cache_key = (transport.target, identity(query, remote_limit))
        try:
            references = transport.search(self._redact(query), remote_limit)
        except Exception:
            status, source = "degraded", "cache"
            with closing(self.connect()) as db, db:
                cached = db.execute("SELECT refs FROM semantic_cache WHERE target=? AND query=?",
                                    cache_key).fetchone()
            references = json.loads(cached[0]) if cached else []
        else:
            status, source = "ok", "honcho"
        with closing(self.connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO semantic_health VALUES (?,?)", (transport.target, status))
            if status == "ok":
                db.execute("INSERT OR REPLACE INTO semantic_cache VALUES (?,?,?)",
                           (*cache_key, json.dumps(references)))
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT * FROM facts WHERE project=? AND kind <> 'verified-learning'", (project,))
            facts = {fact_reference(project, row["id"], row["content"], row["evidence"]): dict(row)
                     for row in rows if row["evidence"]}
        ranked = [facts[ref] for ref in dict.fromkeys(map(tuple, references)) if ref in facts]
        if not ranked:
            ranked = self._local_search(project, query, limit)
            source = "sqlite"
        else:
            ranked = _fuse_rankings(ranked, self._local_search(project, query, remote_limit), limit)
        return {"status": status, "source": source, "facts": ranked[:limit]}
