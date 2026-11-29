"""Validate a perspective packet and publish a project-local report for review."""

import json
import os
import re
import stat
import sys
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
from uuid import uuid4

from .process import git

PERSPECTIVES = (
    "philosophical", "historical", "political", "social", "cultural",
    "linguistic_philological", "legal", "ethical", "economic", "religious", "regional",
)


class ScopeViolation(ValueError):
    pass


def worktree_root(path):
    root = Path(git(path, "rev-parse", "--show-toplevel")).resolve(strict=True)
    if not (root / ".git").exists() or not path.is_relative_to(root):
        raise ScopeViolation("Git did not identify the current worktree")
    if path != root:
        scoped_path(root, path.relative_to(root))
    return root


def scoped_path(root, relative):
    """Check lexical and resolved prefixes, including those of a future file."""
    path = Path(relative)
    if path.anchor or ".." in path.parts or not path.parts:
        raise ScopeViolation("expected a project-relative path without traversal")
    is_reserved = getattr(os.path, "isreserved", None)
    if any(":" in part or (is_reserved(part) if is_reserved else Path(part).is_reserved())
           for part in path.parts):
        raise ScopeViolation("expected an ordinary filesystem path")
    candidate = root
    for part in path.parts:
        candidate /= part
        try:
            resolved = candidate.resolve()
        except (OSError, RuntimeError, ValueError) as exc:
            raise ScopeViolation("cannot resolve project path") from exc
        for location in (candidate, resolved):
            if not location.is_relative_to(root):
                raise ScopeViolation("path leaves the current worktree")
            for parent in (location, *location.parents):
                if parent == root:
                    break
                marker = parent / ".git"
                if marker.exists() or marker.is_symlink():
                    raise ScopeViolation("path enters a different Git worktree")
    return candidate


def fields(value, names, label):
    if not isinstance(value, dict) or value.keys() != set(names.split()):
        raise ValueError(f"{label} has missing or unknown fields")


def array(value, label):
    if not isinstance(value, list):
        raise ValueError(f"{label} must be an array")
    return value


def nonempty(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be nonempty text")


def optional_text(value, label):
    if value is not None:
        nonempty(value, label)


def enum(value, choices, label):
    if value not in choices:
        raise ValueError(f"{label} has an unknown value")


def register(record, prefix, registry):
    identifier = record["id"]
    if not isinstance(identifier, str) or not re.fullmatch(rf"{prefix}-[0-9]{{3,6}}", identifier):
        raise ValueError(f"invalid {prefix} identifier")
    if identifier in registry:
        raise ValueError(f"duplicate identifier {identifier}")
    registry[identifier] = record


def reference(identifier, registry, label):
    if not isinstance(identifier, str) or identifier not in registry:
        raise ValueError(f"{label} references an unknown identifier")
    return registry[identifier]


def validate_sources(sources):
    registry = {}
    for source in array(sources, "sources"):
        fields(source, "id title url version accessed_at source_criticism", "source")
        register(source, "S", registry)
        for key in ("title", "url", "version", "accessed_at", "source_criticism"):
            nonempty(source[key], f"source.{key}")
        url = urlsplit(source["url"])
        if (url.scheme not in ("http", "https") or not url.hostname
                or url.username is not None or url.password is not None
                or "\\" in source["url"]
                or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in source["url"])):
            raise ValueError("source.url must use HTTP(S) without credentials")
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", source["accessed_at"]):
            raise ValueError("source.accessed_at must use YYYY-MM-DD")
        date.fromisoformat(source["accessed_at"])
    return registry


def assess_evidence(evidence, sources):
    available = set()
    stale = False
    for entry in array(evidence, "claim.evidence"):
        fields(entry, "source_id locator relation availability", "evidence")
        reference(entry["source_id"], sources, "evidence.source_id")
        nonempty(entry["locator"], "evidence.locator")
        enum(entry["relation"], ("supports", "contradicts", "context"), "evidence.relation")
        enum(entry["availability"], ("available", "unavailable", "stale"), "evidence.availability")
        if entry["relation"] != "context":
            if entry["availability"] == "available":
                available.add(entry["relation"])
            elif entry["availability"] == "stale":
                stale = True
    if available == {"supports", "contradicts"}:
        return "mixed"
    if available == {"supports"}:
        return "supported"
    if available == {"contradicts"}:
        return "contradicted"
    return "stale" if stale else "unverified"


def assess_claims(claims, sources):
    registry = {}
    for claim in array(claims, "claims"):
        fields(claim, "id type text standpoint context criterion uncertainty evidence", "claim")
        enum(claim["type"], ("observation", "interpretation", "value_judgement"), "claim.type")
        for key in ("text", "standpoint", "context"):
            nonempty(claim[key], f"claim.{key}")
        if claim["type"] == "value_judgement":
            nonempty(claim["criterion"], "claim.criterion")
        elif claim["criterion"] is not None:
            raise ValueError("claim.criterion is reserved for value judgements")
        assessment = assess_evidence(claim["evidence"], sources)
        if assessment == "supported":
            optional_text(claim["uncertainty"], "claim.uncertainty")
        else:
            nonempty(claim["uncertainty"], "claim.uncertainty")
        register({**claim, "assessment": assessment}, "C", registry)
    return registry


def claim_references(identifiers, claims, label):
    seen = set()
    for identifier in array(identifiers, label):
        reference(identifier, claims, label)
        if identifier in seen:
            raise ValueError(f"{label} contains duplicate identifiers")
        seen.add(identifier)
    return seen


def validate_history(history, claims):
    fields(history, "context narrative terminology alternatives contradictions uncertainty", "historical_reasoning")
    nonempty(history["context"], "historical_reasoning.context")
    nonempty(history["narrative"], "historical_reasoning.narrative")
    optional_text(history["uncertainty"], "historical_reasoning.uncertainty")
    for term in array(history["terminology"], "historical_reasoning.terminology"):
        fields(term, "term context risk", "terminology")
        for key in ("term", "context", "risk"):
            nonempty(term[key], f"terminology.{key}")
    alternatives = set()
    for alternative in array(history["alternatives"], "historical_reasoning.alternatives"):
        fields(alternative, "claim_id mechanism counterargument discriminating_check", "alternative")
        identifier = alternative["claim_id"]
        claim = reference(identifier, claims, "alternative.claim_id")
        if claim["type"] != "interpretation" or identifier in alternatives:
            raise ValueError("each alternative requires a distinct interpretation")
        alternatives.add(identifier)
        for key in ("mechanism", "counterargument", "discriminating_check"):
            nonempty(alternative[key], f"alternative.{key}")
    conflicted = set()
    for contradiction in array(history["contradictions"], "historical_reasoning.contradictions"):
        fields(contradiction, "claim_ids reason", "contradiction")
        pair = claim_references(contradiction["claim_ids"], claims, "contradiction.claim_ids")
        if len(pair) != 2:
            raise ValueError("each contradiction requires two distinct claims")
        nonempty(contradiction["reason"], "contradiction.reason")
        conflicted.update(pair)
    return conflicted


def assess_card(card, claims, conflicted, name):
    fields(card, "claim_ids limitation not_applicable escalation_target", name)
    ids = claim_references(card["claim_ids"], claims, f"{name}.claim_ids")
    limitation, target = card["limitation"], card["escalation_target"]
    optional_text(limitation, f"{name}.limitation")
    optional_text(target, f"{name}.escalation_target")
    if type(card["not_applicable"]) is not bool:
        raise ValueError(f"{name}.not_applicable must be boolean")
    if card["not_applicable"]:
        if ids or limitation is None or target is not None:
            raise ValueError(f"{name}: invalid fields for a non-applicable perspective")
        return {**card, "status": "not_applicable", "decision": None}
    insufficient = not ids or ids & conflicted or any(claims[i]["assessment"] != "supported" for i in ids)
    if (insufficient or target is not None) and limitation is None:
        raise ValueError(f"{name}: a limitation is required")
    if limitation is not None:
        return {**card, "status": "insufficient_evidence", "decision": "escalate" if target else "abstain"}
    return {**card, "status": "supported", "decision": "answer"}


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError(f"invalid JSON constant {value}")


def assess_packet(path):
    packet = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object,
                        parse_constant=reject_constant)
    fields(packet, "schema_version question perspectives sources claims historical_reasoning", "packet")
    if type(packet["schema_version"]) is not int or packet["schema_version"] != 1:
        raise ValueError("schema_version must be integer 1")
    nonempty(packet["question"], "question")
    sources = validate_sources(packet["sources"])
    claims = assess_claims(packet["claims"], sources)
    history = packet["historical_reasoning"]
    conflicted = validate_history(history, claims)
    fields(packet["perspectives"], " ".join(PERSPECTIVES), "perspectives")
    cards = {name: assess_card(packet["perspectives"][name], claims, conflicted, name)
             for name in PERSPECTIVES}
    if (cards["historical"]["status"] == "supported"
            and len(history["alternatives"]) < 2 and history["uncertainty"] is None):
        raise ValueError("supported historical perspective requires competing explanations or uncertainty")
    decisions = {card["decision"] for card in cards.values()}
    decision = next((kind for kind in ("escalate", "abstain", "answer") if kind in decisions), "abstain")
    return {**packet, "claims": list(claims.values()), "perspectives": cards, "decision": decision}


def publish(root, relative, payload):
    path = scoped_path(root, relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    path = scoped_path(root, relative)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(payload.encode("utf-8"))
        # Windows rename is atomic and refuses to replace an existing destination.
        if os.name == "nt":
            temporary.rename(path)
        else:
            path.hardlink_to(temporary)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def diagnostic(code, reason):
    print(f"{code}: {reason}", file=sys.stderr)
    return 1


def run_perspective(repo, input_path, *, enable, promote):
    if not enable:
        return diagnostic("disabled", "pass --enable to build a perspective report")
    if promote:
        return diagnostic("review_required", "promotion requires an independent review")
    try:
        root = worktree_root(Path.cwd().resolve())
        if Path(repo).resolve(strict=True) != root:
            raise ScopeViolation("--repo must name the current Git worktree root")
        source = scoped_path(root, input_path)
    except (OSError, RuntimeError, ValueError) as exc:
        return diagnostic("scope_violation", exc)
    try:
        if not stat.S_ISREG(source.stat().st_mode):
            raise ValueError("--input must name a regular file")
        report = assess_packet(source)
    except (OSError, ValueError, RecursionError) as exc:
        return diagnostic("invalid_input", exc)
    report_id = str(uuid4())
    relative = f".vanguard/research/perspectives/{report_id}.json"
    report.update(report_id=report_id, project_root=str(root), report_path=relative, review_status="review_only")
    # ASCII escapes preserve Unicode even when redirected stdout uses a legacy code page.
    payload = json.dumps(report, indent=2) + "\n"
    try:
        publish(root, relative, payload)
    except ScopeViolation as exc:
        return diagnostic("scope_violation", exc)
    except OSError as exc:
        return diagnostic("write_failed", exc)
    print(payload, end="")
    return 0
