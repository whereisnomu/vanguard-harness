"""Immutable, project-scoped metadata from controller attempt finalization."""

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from decimal import Decimal

from . import __version__
from .evaluation import is_link
from .learning import project_learning_dir

CATEGORIES = frozenset({"unclassified", "implementation", "review", "research"})
STRATEGIES = frozenset({"implementer", "reviewer", "researcher"})
EVIDENCE_CLASSES = frozenset({"fixture", "live-route", "unknown"})
METRICS = {
    "retry_count": (int,), "recovery_count": (int,), "context_switch_count": (int,),
    "duration_seconds": (int, float), "total_tokens": (int,), "cost_usd": (int, float),
}
CHECKS = frozenset({"passed", "failed"})


class EpisodeConflict(ValueError):
    """The attempt already has a different immutable episode."""


def fingerprint(value):
    return hashlib.sha256(_canonical(value).encode("ascii")).hexdigest()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def _bounded(value, types, maximum):
    return type(value) in types and 0 <= value <= maximum


class EpisodeStore:
    def __init__(self, learning_root, repo):
        project = project_learning_dir(learning_root, repo)
        self.project_id = project.name
        self.path = project / "episodes.sqlite3"
        self.learning_root = learning_root
        self.repo = repo

    def record(self, facts):
        """Validate and atomically insert an attempt, or return its existing identity."""
        if set(facts) != {
            "run_id", "task_id", "attempt", "category", "strategy", "route_sha256",
            "strategy_sha256", "served_model_version_sha256", "verification", "outcome",
            "evidence_class", "evidence_ref", "checks", "metrics", "vanguard_revision",
        }:
            raise ValueError("Invalid episode fields")
        run_id, task_id, attempt = (facts[key] for key in ("run_id", "task_id", "attempt"))
        if (not _matches(r"[0-9a-f]{12}", run_id)
                or not _matches(r"[a-z][a-z0-9-]{0,39}", task_id)
                or not _bounded(attempt, (int,), 2**31 - 1) or attempt == 0):
            raise ValueError("Invalid episode attempt identity")
        if (facts["category"] not in tuple(CATEGORIES) or facts["strategy"] not in tuple(STRATEGIES)
                or facts["evidence_class"] not in tuple(EVIDENCE_CLASSES)
                or facts["verification"] not in ("verified", "unverified")
                or facts["outcome"] not in ("accepted", "rejected", "unknown")
                or (facts["verification"] == "verified") != (facts["outcome"] == "accepted")):
            raise ValueError("Invalid episode classification")
        for key in ("route_sha256", "strategy_sha256", "served_model_version_sha256"):
            value = facts[key]
            if value is not None and not _matches(r"[0-9a-f]{64}", value):
                raise ValueError("Invalid episode fingerprint")
        if not _matches(r"[0-9]{1,6}(\.[0-9]{1,6}){2}", facts["vanguard_revision"]):
            raise ValueError("Invalid Vanguard revision")
        ref = facts["evidence_ref"]
        if ref is not None and not _matches(
            rf"\.vanguard/runs/[0-9a-f]{{12}}/evaluation/{task_id}/{attempt}\.json", ref
        ):
            raise ValueError("Invalid episode evidence reference")
        checks, metrics = facts["checks"], facts["metrics"]
        if (not isinstance(checks, dict) or set(checks) != CHECKS
                or any(value is not None and not _bounded(value, (int,), 2**31 - 1)
                       for value in checks.values())):
            raise ValueError("Invalid episode check counts")
        if (not isinstance(metrics, dict) or set(metrics) != METRICS.keys()
                or any(value is not None and not _bounded(value, METRICS[key], 2**53)
                       for key, value in metrics.items())):
            raise ValueError("Invalid episode metrics")

        episode_id = fingerprint([self.project_id, run_id, task_id, attempt])
        row = _canonical({"schema_version": 1, "project_id": self.project_id,
                          "episode_id": episode_id, **facts})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for path in (self.path.parent, self.path, self.path.with_name("episodes.sqlite3-journal")):
            try:
                linked = is_link(path.lstat())
            except FileNotFoundError:
                continue
            if linked:
                raise ValueError("Linked episode store path")
        with closing(sqlite3.connect(self.path, timeout=30)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS episodes "
                       "(episode_id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
            db.execute("CREATE TRIGGER IF NOT EXISTS episodes_no_update "
                       "BEFORE UPDATE ON episodes BEGIN "
                       "SELECT RAISE(ABORT, 'episodes are append-only'); END")
            db.execute("CREATE TRIGGER IF NOT EXISTS episodes_no_delete "
                       "BEFORE DELETE ON episodes BEGIN "
                       "SELECT RAISE(ABORT, 'episodes are append-only'); END")
            db.execute("INSERT INTO episodes VALUES (?, ?) ON CONFLICT(episode_id) DO NOTHING",
                       (episode_id, row))
            saved, = db.execute("SELECT payload FROM episodes WHERE episode_id = ?",
                                (episode_id,)).fetchone()
            if saved != row:
                raise EpisodeConflict("Episode replay conflicts with the original attempt")
        if facts["outcome"] == "accepted" and facts["evidence_ref"]:
            from .learning_proposals import suggest_failure_proposals
            suggest_failure_proposals(self.learning_root, self.repo, episode_id)
        return episode_id


def attempt_facts(task, selection, evidence_class):
    role = task.get("role", "implementer")
    route = [selection.get(key) for key in ("profile", "backend", "model")]
    route = [value if isinstance(value, str) else None for value in route]
    category = task.get("category")
    return {
        "category": category if isinstance(category, str) and category in CATEGORIES else "unclassified",
        "strategy": role,
        "route_sha256": fingerprint(route) if any(value is not None for value in route) else None,
        "strategy_sha256": fingerprint([role, route]),
        "evidence_class": evidence_class,
        "vanguard_revision": __version__,
    }


def observed_usage(journal, key):
    """Use complete per-attempt observations from the controller dispatch journal."""
    if journal is None or journal.broken:
        return None, None
    with journal.lock:
        rows = [row for row in journal.rows if (row["task_id"], row["attempt"]) == key]
    allowed = {row["correlation_id"] for row in rows
               if row["kind"] == "decision" and row["operation"] == "model" and row["decision"] == "allow"}
    results = [row for row in rows if row["kind"] == "result" and row["correlation_id"] in allowed]
    if not results or len(results) != len(allowed):
        return None, None
    tokens = None
    if all(row.get("usage_complete") is True for row in results):
        counts = [_total_tokens(row.get("usage")) for row in results]
        if all(count is not None for count in counts):
            tokens = sum(counts)
    cost = None
    if all(row["cost_usd"] is not None for row in results):
        cost = float(sum(Decimal(str(row["cost_usd"])) for row in results))
    return (tokens if _bounded(tokens, (int,), 2**53) else None,
            cost if _bounded(cost, (float,), 2**53) else None)


def _total_tokens(usage):
    if not isinstance(usage, dict):
        return None
    counts = [usage["total_tokens"]] if "total_tokens" in usage else [
        usage.get("prompt_tokens"), usage.get("completion_tokens"),
    ]
    return sum(counts) if all(_bounded(count, (int,), 2**53) for count in counts) else None
