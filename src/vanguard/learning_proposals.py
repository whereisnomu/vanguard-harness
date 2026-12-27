"""Project-local route and workflow proposals and human decisions."""

import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from .evaluation import is_link
from .learning import project_learning_dir
from .learning_comparison import compare
from .learning_episodes import fingerprint


def _proposal(learning_root, repo, manifest, scope, acceptance, rollback):
    if scope not in ("route", "workflow") or not acceptance.strip() or not rollback.strip():
        raise ValueError("A proposal requires a scope, acceptance criteria, and rollback criteria")

    report = compare(learning_root, repo, manifest)
    if not report["proposal_eligible"]:
        raise ValueError("Comparison evidence is ineligible for a proposal")

    refs = [observation["reference"] for case in report["scenarios"]
            for observation in case["observations"].values()]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if report["as_of"] > now or any(not ref["observed_at"] <= now < ref["expires_at"] for ref in refs):
        raise ValueError("Comparison evidence is stale or not yet valid")

    return {
        **{key: report[key] for key in ("schema_version", "project_id", "baseline", "candidate",
                                       "minimum_sample_rule", "manifest_sha256", "evidence_sha256",
                                       "limitations")},
        "scope": scope,
        "evidence_ids": sorted(ref["evidence_id"] for ref in refs),
        "acceptance_criteria": acceptance,
        "rollback_criteria": rollback,
    }


def _database(learning_root, repo):
    project = project_learning_dir(learning_root, repo)
    path = project / "strategy-proposals.sqlite3"
    for part in (project, path, *(path.with_name(path.name + suffix)
                                 for suffix in ("-journal", "-wal", "-shm"))):
        try:
            if is_link(part.lstat()):
                raise ValueError("Linked proposal store path")
        except FileNotFoundError:
            continue
    return path


def create_proposal(learning_root, repo, manifest, scope, acceptance, rollback):
    proposal = _proposal(learning_root, repo, manifest, scope, acceptance, rollback)
    revision = fingerprint(proposal)
    path = _database(learning_root, repo)
    # Eligible evidence already resides in this project directory.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS proposals (
            revision TEXT PRIMARY KEY, payload TEXT NOT NULL,
            decision TEXT CHECK (decision IN ('approve', 'reject'))
        )""")
        db.execute("INSERT INTO proposals (revision, payload) VALUES (?, ?) ON CONFLICT DO NOTHING",
                   (revision, json.dumps(proposal, sort_keys=True)))
        (stored,) = db.execute("SELECT payload FROM proposals WHERE revision = ?", (revision,)).fetchone()
        if fingerprint(json.loads(stored)) != revision:
            raise ValueError("Stored proposal content does not match its revision")
    return {**proposal, "proposal_sha256": revision}


def review_proposal(learning_root, repo, manifest, revision, evidence, decision):
    if not all(re.fullmatch(r"[0-9a-f]{64}", digest) for digest in (revision, evidence)):
        raise ValueError("Review requires exact proposal and evidence SHA-256 digests")
    if decision not in ("approve", "reject"):
        raise ValueError("Review requires an explicit approve or reject decision")

    path = _database(learning_root, repo)
    if not path.exists():
        raise ValueError("Unknown proposal revision for this project")
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT payload, decision FROM proposals WHERE revision = ?", (revision,)).fetchone()
        if row is None:
            raise ValueError("Unknown proposal revision for this project")
        payload, existing = row
        proposal = json.loads(payload)
        if fingerprint(proposal) != revision or proposal["project_id"] != path.parent.name:
            raise ValueError("Stored proposal content or project does not match its revision")
        if proposal["evidence_sha256"] != evidence:
            raise ValueError("Review evidence digest does not match the proposal")

        current = _proposal(learning_root, repo, manifest, proposal["scope"],
                            proposal["acceptance_criteria"], proposal["rollback_criteria"])
        if fingerprint(current) != revision:
            raise ValueError("Comparison manifest or evidence changed since proposal creation")
        if existing is None:
            db.execute("UPDATE proposals SET decision = ? WHERE revision = ?", (decision, revision))
        elif existing != decision:
            raise ValueError("Proposal already has a conflicting decision")
    return {"project_id": proposal["project_id"], "proposal_sha256": revision,
            "evidence_sha256": evidence, "decision": decision}
