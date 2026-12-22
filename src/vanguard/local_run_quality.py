"""Fail-closed quality decisions for local model artifacts.

The module deliberately keeps the evaluator at an untrusted data seam.  It
accepts already decoded JSON, reads the artifact only from the manifest, and
returns a bounded decision assembled by the controller.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path


SCHEMA_VERSION = 1
MIN_CONFIDENCE = 0.8
MAX_JSON_BYTES = 1_000_000
MAX_CRITERIA = 64
ID_RE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
VERDICTS = {"pass", "fail", "abstain"}
SEVERITIES = {"none", "repairable", "blocking", "insufficient_evidence"}
OVERALLS = {"pass", "revise", "reject", "abstain"}
REASONS = {
    "accepted",
    "disabled",
    "manifest_invalid",
    "artifact_unavailable",
    "artifact_digest_mismatch",
    "artifact_identity_mismatch",
    "rubric_mismatch",
    "evaluator_failure",
    "evaluator_response_invalid",
    "criteria_missing",
    "criteria_duplicate",
    "criteria_invalid",
    "evidence_missing",
    "evidence_invalid",
    "insufficient_evidence",
    "blocking_criterion_failed",
    "repairable_criteria_failed",
    "revision_budget_exhausted",
    "evaluator_decision_mismatch",
}


def _safe_id(value):
    return isinstance(value, str) and bool(ID_RE.fullmatch(value))


def _safe_version(value):
    return type(value) is int and 1 <= value <= 1_000_000


def _safe_digest(value):
    return isinstance(value, str) and bool(HEX64_RE.fullmatch(value))


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _hash(value):
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _safe_budget(manifest):
    raw = manifest.get("revision_budget", 0)
    if isinstance(raw, dict):
        limit, spent = raw.get("limit"), raw.get("spent", 0)
    else:
        limit, spent = raw, 0
    if type(limit) is not int or type(spent) is not int or not 0 <= spent <= limit <= 100:
        return None
    return {"limit": limit, "spent": spent, "remaining": limit - spent}


def _manifest_summary(manifest, digest=None):
    artifact = manifest.get("artifact") if isinstance(manifest, dict) else None
    if not isinstance(artifact, dict):
        artifact = {}
    return {
        "id": artifact.get("id") if _safe_id(artifact.get("id")) else None,
        "version": artifact.get("version") if _safe_version(artifact.get("version")) else None,
        "sha256": digest if _safe_digest(digest) else None,
    }


def _base_result(manifest=None, *, decision="review_required", reason="manifest_invalid",
                 artifact_digest=None, budget=None, criteria=None):
    manifest = manifest if isinstance(manifest, dict) else {}
    budget = budget or _safe_budget(manifest) or {"limit": 0, "spent": 0, "remaining": 0}
    safe_reason = reason if reason in REASONS else "manifest_invalid"
    result = {
        "schema_version": SCHEMA_VERSION,
        "decision": decision,
        "reason": safe_reason,
        "artifact": _manifest_summary(manifest, artifact_digest),
        "criteria": criteria or [],
        "revision_budget": budget,
        "live_model_gate": "not_verified",
    }
    result["input_digest"] = _hash({
        "artifact": result["artifact"],
        "criteria": result["criteria"],
        "budget": budget,
    })
    return result


def _invalid(manifest, reason, *, digest=None, budget=None):
    return _base_result(manifest, reason=reason, artifact_digest=digest, budget=budget)


def _validate_manifest(manifest):
    if not isinstance(manifest, dict) or manifest.get("schema_version") != SCHEMA_VERSION:
        return None, "manifest_invalid"
    if not isinstance(manifest.get("rubric_version"), str) or not 1 <= len(manifest["rubric_version"]) <= 64:
        return None, "manifest_invalid"
    artifact = manifest.get("artifact")
    if not isinstance(artifact, dict) or not _safe_id(artifact.get("id")) or not _safe_version(artifact.get("version")):
        return None, "manifest_invalid"
    path = artifact.get("path")
    if not isinstance(path, str) or not path or len(path) > 4096:
        return None, "manifest_invalid"
    expected = artifact.get("sha256")
    if expected is not None and not _safe_digest(expected):
        return None, "manifest_invalid"
    criteria = manifest.get("criteria")
    if not isinstance(criteria, list) or not 1 <= len(criteria) <= MAX_CRITERIA:
        return None, "manifest_invalid"
    if any(not _safe_id(item) for item in criteria):
        return None, "manifest_invalid"
    if len(set(criteria)) != len(criteria):
        return None, "criteria_duplicate"
    budget = _safe_budget(manifest)
    if budget is None:
        return None, "manifest_invalid"
    return {"artifact": artifact, "criteria": criteria, "budget": budget}, None


def _safe_evidence(value):
    if not isinstance(value, dict) or set(value) - {"kind", "x", "y", "width", "height"}:
        return None
    kind = value.get("kind")
    if kind == "frame" and set(value) == {"kind"}:
        return {"kind": "frame"}
    if kind != "region" or set(value) != {"kind", "x", "y", "width", "height"}:
        return None
    coords = [value.get(key) for key in ("x", "y", "width", "height")]
    if any(type(item) is not int for item in coords):
        return None
    x, y, width, height = coords
    if not (0 <= x <= 4096 and 0 <= y <= 4096 and 1 <= width <= 4096 and 1 <= height <= 4096):
        return None
    return {"kind": "region", "x": x, "y": y, "width": width, "height": height}


def _criterion_result(item):
    if not isinstance(item, dict):
        return None, "criteria_invalid"
    criterion_id = item.get("id")
    verdict = item.get("verdict")
    severity = item.get("severity")
    confidence = item.get("confidence")
    evidence = item.get("evidence")
    if not _safe_id(criterion_id) or verdict not in VERDICTS or severity not in SEVERITIES:
        return None, "criteria_invalid"
    if type(confidence) not in (int, float) or not math.isfinite(confidence) or not 0 <= confidence <= 1:
        return None, "criteria_invalid"
    safe_evidence = _safe_evidence(evidence) if evidence is not None else None
    if verdict == "abstain":
        if severity != "insufficient_evidence":
            return None, "criteria_invalid"
    elif safe_evidence is None:
        return None, "evidence_missing" if evidence is None else "evidence_invalid"
    if verdict == "pass" and severity != "none":
        return None, "criteria_invalid"
    if verdict == "fail" and severity not in {"repairable", "blocking"}:
        return None, "criteria_invalid"
    return {
        "id": criterion_id,
        "verdict": verdict,
        "severity": severity,
        "confidence": round(float(confidence), 4),
        "evidence": safe_evidence,
    }, None


def _response_digest(response, artifact):
    criteria = response.get("criteria", []) if isinstance(response, dict) else []
    safe = []
    for item in criteria if isinstance(criteria, list) else []:
        if isinstance(item, dict):
            safe.append({key: item.get(key) for key in ("id", "verdict", "severity", "confidence", "evidence")})
    return _hash({
        "artifact": {key: artifact.get(key) for key in ("id", "version", "sha256")},
        "rubric_version": response.get("rubric_version") if isinstance(response, dict) else None,
        "overall": response.get("overall") if isinstance(response, dict) else None,
        "criteria": safe,
    })


def evaluate_quality(manifest, response):
    """Return a bounded, controller-computed quality decision.

    Invalid or uncertain input returns review_required instead of raising.  The
    returned object never contains the artifact path, evaluator observation or
    exception text.
    """
    if isinstance(manifest, dict) and manifest.get("enabled") is False:
        return _base_result(manifest, decision="disabled", reason="disabled")
    parsed, manifest_error = _validate_manifest(manifest)
    if manifest_error:
        return _invalid(manifest, manifest_error)
    artifact = parsed["artifact"]
    budget = parsed["budget"]
    path = Path(artifact["path"]).expanduser()
    try:
        if path.is_symlink() or not path.is_file():
            return _invalid(manifest, "artifact_unavailable", budget=budget)
        data = path.read_bytes()
    except (OSError, ValueError):
        return _invalid(manifest, "artifact_unavailable", budget=budget)
    digest = hashlib.sha256(data).hexdigest()
    if artifact.get("sha256") and artifact["sha256"] != digest:
        return _invalid(manifest, "artifact_digest_mismatch", digest=digest, budget=budget)
    if not isinstance(response, dict):
        return _invalid(manifest, "evaluator_failure", digest=digest, budget=budget)
    if response.get("schema_version") != SCHEMA_VERSION:
        return _invalid(manifest, "evaluator_response_invalid", digest=digest, budget=budget)
    response_artifact = response.get("artifact")
    if not isinstance(response_artifact, dict):
        return _invalid(manifest, "evaluator_response_invalid", digest=digest, budget=budget)
    if any(response_artifact.get(key) != artifact.get(key) for key in ("id", "version")):
        return _invalid(manifest, "artifact_identity_mismatch", digest=digest, budget=budget)
    if response_artifact.get("sha256") != digest:
        return _invalid(manifest, "artifact_digest_mismatch", digest=digest, budget=budget)
    if response.get("rubric_version") != manifest["rubric_version"]:
        return _invalid(manifest, "rubric_mismatch", digest=digest, budget=budget)
    if response.get("overall") not in OVERALLS or not isinstance(response.get("criteria"), list):
        return _invalid(manifest, "evaluator_response_invalid", digest=digest, budget=budget)
    if len(response["criteria"]) > MAX_CRITERIA:
        return _invalid(manifest, "criteria_invalid", digest=digest, budget=budget)
    safe_criteria = []
    seen = set()
    for item in response["criteria"]:
        safe_item, error = _criterion_result(item)
        if error:
            return _invalid(manifest, error, digest=digest, budget=budget)
        if safe_item["id"] in seen:
            return _invalid(manifest, "criteria_duplicate", digest=digest, budget=budget)
        seen.add(safe_item["id"])
        safe_criteria.append(safe_item)
    required = set(parsed["criteria"])
    if seen != required:
        reason = "criteria_invalid" if not seen.issubset(required) else "criteria_missing"
        return _invalid(manifest, reason, digest=digest, budget=budget)
    safe_criteria.sort(key=lambda item: item["id"])
    if any(item["verdict"] == "abstain" or item["confidence"] < MIN_CONFIDENCE for item in safe_criteria):
        result = _base_result(manifest, reason="insufficient_evidence", artifact_digest=digest,
                              budget=budget, criteria=safe_criteria)
        result["input_digest"] = _response_digest(response, artifact)
        return result
    blocking = [item for item in safe_criteria if item["verdict"] == "fail" and item["severity"] == "blocking"]
    repairable = [item for item in safe_criteria if item["verdict"] == "fail" and item["severity"] == "repairable"]
    if blocking:
        result = _base_result(manifest, decision="rejected", reason="blocking_criterion_failed",
                              artifact_digest=digest, budget=budget, criteria=safe_criteria)
    elif repairable and budget["remaining"] > 0:
        result = _base_result(manifest, decision="revise", reason="repairable_criteria_failed",
                              artifact_digest=digest, budget=budget, criteria=safe_criteria)
        result["next_revision"] = {
            "criterion_ids": [item["id"] for item in repairable],
            "evidence": [item["evidence"] for item in repairable],
            "cost": 1,
        }
    elif repairable:
        result = _base_result(manifest, decision="rejected", reason="revision_budget_exhausted",
                              artifact_digest=digest, budget=budget, criteria=safe_criteria)
    elif response["overall"] != "pass":
        result = _base_result(manifest, reason="evaluator_decision_mismatch", artifact_digest=digest,
                              budget=budget, criteria=safe_criteria)
    else:
        result = _base_result(manifest, decision="accepted", reason="accepted", artifact_digest=digest,
                              budget=budget, criteria=safe_criteria)
    result["input_digest"] = _response_digest(response, artifact)
    return result


def _load_json(path):
    path = Path(path).expanduser()
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate_json_key")
            result[key] = value
        return result

    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_JSON_BYTES:
            raise ValueError("input_unavailable")
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=pairs)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
        raise ValueError("json_invalid") from error


def evaluate_quality_files(manifest_path, response_path):
    """CLI/MCP adapter with fixed, non-sensitive error codes."""
    try:
        manifest = _load_json(manifest_path)
    except ValueError:
        return _invalid({}, "manifest_invalid")
    try:
        response = _load_json(response_path)
    except ValueError:
        return _invalid(manifest, "evaluator_response_invalid")
    return evaluate_quality(manifest, response)


def quality_exit_code(decision):
    return {"accepted": 0, "disabled": 0, "revise": 2, "review_required": 3, "rejected": 4}.get(decision, 3)
