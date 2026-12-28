"""Project-local route and workflow proposals and human decisions."""

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .evaluation import is_link
from .learning import _same_path, project_learning_dir
from .learning_comparison import _decode, _read_episodes, compare
from .learning_episodes import EpisodeStore, fingerprint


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


_LESSONS = {
    "check_failure": "Reproduce the failing check before changing the implementation and verify the correction with the same check.",
    "timeout": "Reproduce the timed-out check and verify the correction with the same check within its limit.",
}


def _read_learning_file(repo, name):
    path = Path(repo).resolve()
    try:
        for part in name.parts:
            path /= part
            if is_link(path.lstat()):
                raise ValueError("Linked learning evidence")
        if not path.is_file() or path.stat().st_size > 8 * 1024 * 1024:
            raise ValueError("Invalid learning evidence file")
        raw = path.read_bytes()
        return _decode(raw.decode("utf-8")), hashlib.sha256(raw).hexdigest()
    except (OSError, UnicodeError, TypeError) as error:
        raise ValueError("Learning evidence is unavailable") from error


def _proof(repo, episode, spec_sha256, failure_type):
    """Read only the controller's pinned check and the corresponding plan."""
    repo = Path(repo).resolve()
    run_id, task_id, attempt = (episode[k] for k in ("run_id", "task_id", "attempt"))
    relative = Path(".vanguard") / "runs" / run_id
    expected = (relative / "evaluation" / task_id / f"{attempt}.json").as_posix()
    if episode["evidence_ref"] != expected:
        raise ValueError("Episode evidence reference does not match its attempt")

    state, _ = _read_learning_file(repo, relative / "state.json")
    plan, plan_digest = _read_learning_file(repo, relative / "plan.json")
    evaluation, digest = _read_learning_file(repo, Path(expected))
    accepted = episode["outcome"] == "accepted"
    if (not isinstance(state, dict) or state.get("run_id") != run_id
            or not _same_path(state.get("repo"), repo)
            or state.get("tasks", {}).get(task_id, {}).get("status") != ("merged" if accepted else "failed")
            or not isinstance(plan, dict) or not isinstance(plan.get("spec"), str)
            or state.get("plan_hash") != hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
            or hashlib.sha256(plan["spec"].encode()).hexdigest() != spec_sha256
            or not isinstance(evaluation, dict) or evaluation.get("schema_version") != 1
            or evaluation.get("run_id") != run_id or evaluation.get("task_id") != task_id
            or evaluation.get("attempt") != attempt or not isinstance(evaluation.get("events"), list)):
        raise ValueError("Learning evidence does not match the project, specification or attempt")
    tasks = [task for task in plan.get("tasks", []) if isinstance(task, dict) and task.get("id") == task_id]
    if len(tasks) != 1 or not isinstance(tasks[0].get("checks"), list):
        raise ValueError("Learning evidence has no matching task checks")
    checks = tasks[0]["checks"]
    matches = {}
    for event in evaluation["events"]:
        if not isinstance(event, dict):
            continue
        index = event.get("operation")
        rev = event.get("revision")
        if (event.get("kind") != "check" or event.get("source") != "controller"
                or event.get("phase") != "acceptance" or event.get("status") != "completed"
                or type(index) is not int or not 0 <= index < len(checks)
                or not isinstance(rev, dict) or event.get("revision_after") != rev
                or not all(isinstance(rev.get(k), str) and re.fullmatch(pattern, rev[k])
                           for k, pattern in (("head", r"[0-9a-f]{40}|[0-9a-f]{64}"),
                                              ("index_sha256", r"[0-9a-f]{64}"),
                                              ("files_sha256", r"[0-9a-f]{64}")))):
            continue
        code = event.get("code")
        timeout = event.get("timeout")
        if type(code) is not int or type(timeout) is not bool:
            continue
        valid = (code == 0 and not timeout) if accepted else (
            timeout if failure_type == "timeout" else code != 0 and not timeout)
        if valid:
            matches[index] = fingerprint([checks[index]])
    if not matches:
        raise ValueError("No matching verified controller check")
    return matches, {"reference": expected, "sha256": digest, "plan_sha256": plan_digest}


def _failure_proposal(learning_root, repo, failures, correction, failure_type, spec_sha256):
    if (failure_type not in _LESSONS or not isinstance(spec_sha256, str)
            or not re.fullmatch(r"[0-9a-f]{64}", spec_sha256)
            or not isinstance(failures, (list, tuple)) or not 2 <= len(failures) <= 50
            or any(not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key)
                   for key in [*failures, correction])
            or len(set([*failures, correction])) != len(failures) + 1):
        raise ValueError("Invalid repeated-failure proposal")
    store = EpisodeStore(learning_root, repo)
    episodes = _read_episodes(store)
    rows = [episodes.get(key) for key in [*sorted(failures), correction]]
    if any(row is None for row in rows):
        raise ValueError("Unknown or invalid learning episode")
    last = rows[-1]
    if (last["outcome"] != "accepted" or last["verification"] != "verified"
            or last["evidence_class"] == "unknown"
            or any(row["outcome"] != "rejected" or row["task_id"] != last["task_id"]
                   or row["category"] != last["category"] or row["evidence_class"] != last["evidence_class"]
                   for row in rows[:-1])):
        raise ValueError("Learning episodes are not comparable")
    proofs = [_proof(repo, row, spec_sha256, failure_type) for row in rows]
    common = set.intersection(*(set(matches.items()) for matches, _ in proofs))
    if not common:
        raise ValueError("Correction does not verify the repeated failing check")
    return {"schema_version": 1, "scope": "verified-learning", "project_id": store.project_id,
            "spec_sha256": spec_sha256, "category": last["category"], "failure_type": failure_type,
            "evidence_class": last["evidence_class"], "failure_ids": sorted(failures),
            "correction_id": correction, "evidence": [proof for _, proof in proofs],
            "evidence_sha256": fingerprint([proof for _, proof in proofs]),
            "lesson": _LESSONS[failure_type]}


def create_failure_proposal(learning_root, repo, failures, correction, failure_type, spec_sha256):
    proposal = _failure_proposal(learning_root, repo, failures, correction, failure_type, spec_sha256)
    revision = fingerprint(proposal)
    with closing(sqlite3.connect(_database(learning_root, repo))) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS proposals (
            revision TEXT PRIMARY KEY, payload TEXT NOT NULL,
            decision TEXT CHECK (decision IN ('approve', 'reject')))""")
        db.execute("INSERT INTO proposals (revision, payload) VALUES (?, ?) ON CONFLICT DO NOTHING",
                   (revision, json.dumps(proposal, sort_keys=True)))
        stored, = db.execute("SELECT payload FROM proposals WHERE revision=?", (revision,)).fetchone()
        if fingerprint(_decode(stored)) != revision:
            raise ValueError("Stored proposal content does not match its revision")
    return {**proposal, "proposal_sha256": revision}


def suggest_failure_proposals(learning_root, repo, correction):
    """Create pending proposals for repeated matching checks, never approve them."""
    store = EpisodeStore(learning_root, repo)
    episodes = _read_episodes(store)
    last = episodes.get(correction)
    if not last or last["outcome"] != "accepted":
        return []
    try:
        plan, _ = _read_learning_file(repo, Path(".vanguard") / "runs" / last["run_id"] / "plan.json")
        spec = hashlib.sha256(plan["spec"].encode()).hexdigest()
    except (ValueError, KeyError, TypeError, AttributeError):
        return []
    proposals = []
    for kind in _LESSONS:
        try:
            passed, _ = _proof(repo, last, spec, kind)
        except ValueError:
            continue
        matching = []
        for key, row in episodes.items():
            if (not row or row["outcome"] != "rejected" or row["task_id"] != last["task_id"]
                    or row["category"] != last["category"] or row["evidence_class"] != last["evidence_class"]):
                continue
            try:
                failed, _ = _proof(repo, row, spec, kind)
            except ValueError:
                continue
            if set(failed.items()) & set(passed.items()):
                matching.append(key)
        if len(matching) >= 2:
            proposals.append(create_failure_proposal(learning_root, repo, matching[:50], correction, kind, spec))
    return proposals


def _load_failure(db, learning_root, repo, revision):
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{64}", revision):
        raise ValueError("Invalid proposal revision")
    row = db.execute("SELECT payload, decision FROM proposals WHERE revision=?", (revision,)).fetchone()
    if row is None:
        raise ValueError("Unknown proposal revision for this project")
    payload, decision = row
    proposal = _decode(payload)
    if (not isinstance(proposal, dict) or proposal.get("scope") != "verified-learning"
            or fingerprint(proposal) != revision or proposal.get("project_id") !=
            EpisodeStore(learning_root, repo).project_id):
        raise ValueError("Stored proposal does not match its project or revision")
    current = _failure_proposal(learning_root, repo, proposal["failure_ids"], proposal["correction_id"],
                                proposal["failure_type"], proposal["spec_sha256"])
    if fingerprint(current) != revision:
        raise ValueError("Learning evidence changed since proposal creation")
    return current, decision


def load_approved_failure(learning_root, repo, revision):
    path = _database(learning_root, repo)
    if not path.is_file():
        raise ValueError("Unknown proposal revision for this project")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        proposal, decision = _load_failure(db, learning_root, repo, revision)
    if decision != "approve":
        raise ValueError("Learning proposal has no human approval")
    return proposal


def review_failure_proposal(learning_root, repo, revision, decision, memory_path):
    if decision not in ("approve", "reject"):
        raise ValueError("Review requires an explicit approve or reject decision")
    path = _database(learning_root, repo)
    if not path.is_file():
        raise ValueError("Unknown proposal revision for this project")
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        proposal, existing = _load_failure(db, learning_root, repo, revision)
        if existing is not None and existing != decision:
            raise ValueError("Proposal already has a conflicting decision")
        db.execute("UPDATE proposals SET decision=? WHERE revision=?", (decision, revision))
    if decision == "approve":
        from .memory import Memory
        Memory(memory_path).store_verified_learning(learning_root, repo, revision)
    return {"project_id": proposal["project_id"], "proposal_sha256": revision, "decision": decision}
