"""Small, fail-closed control-plane contracts for durable Vanguard runs.

The module stores metadata and digests only.  It deliberately does not capture prompts,
responses, secrets, or make authorization decisions on behalf of a worker.  The decision
record is the seam a future policy enforcement point can use before a side effect.
"""

import hashlib
import json
import os
import re
from datetime import datetime
from pathlib import Path, PurePosixPath

from .agents import tools_for
from .contracts import ContractError, safe_relative, task_risk_tier
from .profiles import HTTP_BACKENDS
from .storage import save_json


def digest(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


SCHEMA_VERSION = 1
POLICY_VERSION = "vanguard-control-plane/v1"
RUN_RISKS = {"low", "moderate", "high", "unassessed"}
DATA_CLASSES = {"local-only", "internal", "confidential", "regulated", "unknown"}
DECISIONS = {"allow", "deny", "approval_required"}
OPERATION_STATUSES = {"completed", "failed", "unknown", "negative", "paused"}
USAGE_STATUSES = {"known", "unknown"}

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_SECRET_KEY = re.compile(
    r"(?:^|_)(?:secret|password|api[_-]?key|authorization|cookie|credential|private[_-]?key|"
    r"prompt|response|raw[_-]?payload|headers?)(?:$|_)", re.IGNORECASE
)


class ControlPlaneError(ValueError):
    """Raised when a control-plane record is unsafe or inconsistent."""


def _error(message):
    raise ControlPlaneError(message)


def _text(value, field, *, max_length=512, required=True):
    if value is None and not required:
        return None
    if not isinstance(value, str) or (required and not value.strip()) or len(value) > max_length:
        _error(f"{field} must be bounded text")
    if any(ord(char) < 32 for char in value):
        _error(f"{field} contains control characters")
    return value


def _id(value, field):
    value = _text(value, field, max_length=128)
    if not _ID.fullmatch(value):
        _error(f"{field} has an invalid identifier")
    return value


def _enum(value, field, values):
    if value not in values:
        _error(f"{field} must be one of {sorted(values)}")
    return value


def _nonnegative(value, field, *, optional=False):
    if value is None and optional:
        return None
    if type(value) is not int or value < 0:
        _error(f"{field} must be a non-negative integer or null")
    return value


def _bounded_list(value, field, *, max_items, item_validator):
    if not isinstance(value, list) or len(value) > max_items:
        _error(f"{field} must be a list of at most {max_items} items")
    result = [item_validator(item, f"{field}[{index}]") for index, item in enumerate(value)]
    if len(set(result)) != len(result):
        _error(f"{field} must not contain duplicates")
    return result


def _path(value, field):
    try:
        return safe_relative(_text(value, field, max_length=512))
    except ContractError as error:
        _error(f"{field}: {error}")


def _reference(value, field):
    value = _text(value, field, max_length=1024)
    if "://" in value or value.startswith("urn:"):
        return value
    return _path(value, field)


def _hash(value, field):
    if value is None:
        return None
    value = _text(value, field, max_length=64)
    if not _SHA256.fullmatch(value):
        _error(f"{field} must be a lowercase SHA-256 digest")
    return value


def _check_keys(value, allowed, field):
    if not isinstance(value, dict):
        _error(f"{field} must be an object")
    _reject_secret_keys(value, field)
    unknown = sorted(set(value) - set(allowed))
    if unknown:
        _error(f"{field} contains unsupported fields: {unknown}")


def _reject_secret_keys(value, field, depth=0):
    if depth > 8:
        _error(f"{field} is nested too deeply")
    if isinstance(value, dict):
        for key, nested in value.items():
            if not isinstance(key, str) or _SECRET_KEY.search(key):
                _error(f"{field} contains a secret or content field")
            _reject_secret_keys(nested, f"{field}.{key}", depth + 1)
    elif isinstance(value, list):
        for index, nested in enumerate(value):
            _reject_secret_keys(nested, f"{field}[{index}]", depth + 1)


def _timestamp(value, field="at"):
    value = _text(value, field, max_length=64)
    if not value.endswith("+00:00") and not value.endswith("Z"):
        _error(f"{field} must be an explicit UTC timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        _error(f"{field} must be an ISO-8601 timestamp")
    if parsed.utcoffset() is None or parsed.utcoffset().total_seconds() != 0:
        _error(f"{field} must be an explicit UTC timestamp")
    return value


def _usage(value):
    allowed = {"status", "input_tokens", "cached_input_tokens", "output_tokens",
               "cost_microunits", "raw_ref"}
    _check_keys(value, allowed, "usage")
    required = allowed - {"raw_ref"}
    if set(value) != allowed and not required <= set(value):
        _error("usage must include all normalized counters")
    status = _enum(value.get("status"), "usage.status", USAGE_STATUSES)
    result = {
        "status": status,
        "input_tokens": _nonnegative(value.get("input_tokens"), "usage.input_tokens", optional=True),
        "cached_input_tokens": _nonnegative(value.get("cached_input_tokens"),
                                             "usage.cached_input_tokens", optional=True),
        "output_tokens": _nonnegative(value.get("output_tokens"), "usage.output_tokens", optional=True),
        "cost_microunits": _nonnegative(value.get("cost_microunits"),
                                         "usage.cost_microunits", optional=True),
        "raw_ref": _reference(value["raw_ref"], "usage.raw_ref") if value.get("raw_ref") else None,
    }
    if status == "unknown" and result["cost_microunits"] is not None:
        _error("unknown usage must not contain a numeric cost")
    if status == "known" and result["cost_microunits"] is None:
        _error("known usage must state cost_microunits or use status unknown")
    return result


def validate_run_envelope(record):
    allowed = {"record_type", "version", "run_id", "task_id", "goal_ref", "spec_hash", "risk_class",
                "data_class", "allowed_tools", "allowed_paths", "provider", "model", "model_version",
                "policy_version", "budgets", "rollback_target", "created_at"}
    _check_keys(record, allowed, "run_envelope")
    if record.get("record_type") != "run_envelope" or record.get("version") != SCHEMA_VERSION:
        _error("run_envelope has an unsupported version or record_type")
    result = dict(record)
    result["run_id"] = _id(record.get("run_id"), "run_id")
    result["task_id"] = _id(record.get("task_id"), "task_id")
    result["goal_ref"] = _text(record.get("goal_ref"), "goal_ref", max_length=512, required=False)
    result["spec_hash"] = _hash(record.get("spec_hash"), "spec_hash")
    if result["goal_ref"] is None and result["spec_hash"] is None:
        _error("run_envelope requires goal_ref or spec_hash")
    result["risk_class"] = _enum(record.get("risk_class"), "risk_class", RUN_RISKS)
    result["data_class"] = _enum(record.get("data_class"), "data_class", DATA_CLASSES)
    result["allowed_tools"] = _bounded_list(
        record.get("allowed_tools"), "allowed_tools", max_items=64,
        item_validator=lambda item, field: _id(item, field),
    )
    result["allowed_paths"] = _bounded_list(
        record.get("allowed_paths"), "allowed_paths", max_items=128,
        item_validator=_path,
    )
    for field in ("provider", "model", "model_version", "policy_version"):
        result[field] = _text(record.get(field), field, max_length=256)
    budgets = record.get("budgets")
    _check_keys(budgets, {"time_seconds", "retry_limit", "cost_limit_microunits", "cost_status"}, "budgets")
    result["budgets"] = {
        "time_seconds": _nonnegative(budgets.get("time_seconds"), "budgets.time_seconds", optional=True),
        "retry_limit": _nonnegative(budgets.get("retry_limit"), "budgets.retry_limit", optional=True),
        "cost_limit_microunits": _nonnegative(budgets.get("cost_limit_microunits"),
                                                "budgets.cost_limit_microunits", optional=True),
        "cost_status": _enum(budgets.get("cost_status"), "budgets.cost_status", USAGE_STATUSES),
    }
    if result["budgets"]["cost_status"] == "unknown" and result["budgets"]["cost_limit_microunits"] is not None:
        _error("unknown cost budget must not contain a numeric limit")
    if result["budgets"]["cost_status"] == "known" and result["budgets"]["cost_limit_microunits"] is None:
        _error("known cost budget must state a numeric limit")
    result["rollback_target"] = _text(record.get("rollback_target"), "rollback_target", max_length=256)
    result["created_at"] = _timestamp(record.get("created_at"), "created_at")
    return result


def validate_policy_decision(record):
    allowed = {"record_type", "version", "decision_id", "run_id", "task_id", "operation_id",
                "policy_version", "decision", "tool", "resource", "action", "reason_code",
                "approval_ref", "at"}
    _check_keys(record, allowed, "policy_decision")
    if record.get("record_type") != "policy_decision" or record.get("version") != SCHEMA_VERSION:
        _error("policy_decision has an unsupported version or record_type")
    result = dict(record)
    for field in ("decision_id", "run_id", "task_id", "operation_id"):
        result[field] = _id(record.get(field), field)
    result["policy_version"] = _text(record.get("policy_version"), "policy_version", max_length=256)
    result["decision"] = _enum(record.get("decision"), "decision", DECISIONS)
    result["tool"] = _id(record.get("tool"), "tool")
    result["resource"] = _reference(record.get("resource"), "resource")
    result["action"] = _id(record.get("action"), "action")
    result["reason_code"] = _id(record.get("reason_code"), "reason_code")
    result["approval_ref"] = (_reference(record["approval_ref"], "approval_ref")
                               if record.get("approval_ref") else None)
    result["at"] = _timestamp(record.get("at"))
    return result


def validate_operation(record):
    allowed = {"record_type", "version", "run_id", "task_id", "operation_id", "idempotency_key",
                "policy_decision_id", "tool", "resource", "action", "status", "evidence_refs",
                "latency_ms", "usage", "payload_digest", "at"}
    _check_keys(record, allowed, "operation")
    if record.get("record_type") != "operation" or record.get("version") != SCHEMA_VERSION:
        _error("operation has an unsupported version or record_type")
    result = dict(record)
    for field in ("run_id", "task_id", "operation_id", "idempotency_key", "policy_decision_id"):
        result[field] = _id(record.get(field), field)
    result["tool"] = _id(record.get("tool"), "tool")
    result["resource"] = _reference(record.get("resource"), "resource")
    result["action"] = _id(record.get("action"), "action")
    result["status"] = _enum(record.get("status"), "status", OPERATION_STATUSES)
    result["evidence_refs"] = _bounded_list(
        record.get("evidence_refs"), "evidence_refs", max_items=32,
        item_validator=_reference,
    )
    result["latency_ms"] = _nonnegative(record.get("latency_ms"), "latency_ms", optional=True)
    result["usage"] = _usage(record.get("usage"))
    result["payload_digest"] = _hash(record.get("payload_digest"), "payload_digest")
    result["at"] = _timestamp(record.get("at"))
    return result


def validate_record(record):
    if not isinstance(record, dict):
        _error("control-plane record must be an object")
    record_type = record.get("record_type")
    if record_type == "run_envelope":
        return validate_run_envelope(record)
    if record_type == "policy_decision":
        return validate_policy_decision(record)
    if record_type == "operation":
        return validate_operation(record)
    _error("unknown control-plane record_type")


def make_run_envelope(*, run_id, task_id, goal_ref, spec_hash, risk_class, data_class,
                      allowed_tools, allowed_paths, provider, model, model_version,
                      policy_version=POLICY_VERSION, time_seconds=None, retry_limit=None,
                      cost_limit_microunits=None, cost_status="unknown", rollback_target,
                      created_at):
    return validate_run_envelope({
        "record_type": "run_envelope", "version": SCHEMA_VERSION, "run_id": run_id,
        "task_id": task_id, "goal_ref": goal_ref, "spec_hash": spec_hash,
        "risk_class": risk_class, "data_class": data_class, "allowed_tools": list(allowed_tools),
        "allowed_paths": list(allowed_paths), "provider": provider, "model": model,
        "model_version": model_version, "policy_version": policy_version,
        "budgets": {"time_seconds": time_seconds, "retry_limit": retry_limit,
                     "cost_limit_microunits": cost_limit_microunits, "cost_status": cost_status},
        "rollback_target": rollback_target, "created_at": created_at,
    })


def make_policy_decision(*, decision_id, run_id, task_id, operation_id, policy_version,
                         decision, tool, resource, action, reason_code, at, approval_ref=None):
    return validate_policy_decision({
        "record_type": "policy_decision", "version": SCHEMA_VERSION,
        "decision_id": decision_id, "run_id": run_id, "task_id": task_id,
        "operation_id": operation_id, "policy_version": policy_version, "decision": decision,
        "tool": tool, "resource": resource, "action": action, "reason_code": reason_code,
        "approval_ref": approval_ref, "at": at,
    })


def make_operation(*, run_id, task_id, operation_id, idempotency_key, policy_decision_id,
                   tool, resource, action, status, evidence_refs=(), latency_ms=None,
                   usage=None, payload_digest=None, at):
    usage = usage or {"status": "unknown", "input_tokens": None, "cached_input_tokens": None,
                      "output_tokens": None, "cost_microunits": None, "raw_ref": None}
    return validate_operation({
        "record_type": "operation", "version": SCHEMA_VERSION, "run_id": run_id,
        "task_id": task_id, "operation_id": operation_id, "idempotency_key": idempotency_key,
        "policy_decision_id": policy_decision_id, "tool": tool, "resource": resource,
        "action": action, "status": status, "evidence_refs": list(evidence_refs),
        "latency_ms": latency_ms, "usage": usage, "payload_digest": payload_digest, "at": at,
    })


def redact_payload(value, depth=0):
    """Return bounded metadata suitable for hashing; raw content is never persisted by the log."""
    if depth > 8:
        return "[NESTED_TOO_DEEPLY]"
    if isinstance(value, dict):
        result = {}
        for key, nested in list(value.items())[:64]:
            if not isinstance(key, str) or _SECRET_KEY.search(key):
                result[str(key)] = "[REDACTED]"
            else:
                result[key] = redact_payload(nested, depth + 1)
        return result
    if isinstance(value, list):
        return [redact_payload(item, depth + 1) for item in value[:64]]
    if isinstance(value, str):
        return value[:256] if len(value) <= 256 else "[TRUNCATED]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return "[UNSUPPORTED]"


def payload_digest(value):
    safe = redact_payload(value)
    try:
        encoded = json.dumps(safe, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError) as error:
        _error(f"payload is not JSON-compatible: {error}")
    return hashlib.sha256(encoded).hexdigest()


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class ControlPlaneLog:
    """Append-only JSONL log with deterministic duplicate and replay handling."""

    def __init__(self, path):
        self.path = Path(path)

    def records(self):
        if not self.path.exists():
            return []
        records = []
        for line_number, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                _error(f"control-plane log has a blank line at {line_number}")
            try:
                value = json.loads(line)
            except json.JSONDecodeError as error:
                _error(f"control-plane log line {line_number} is not JSON: {error.msg}")
            records.append(validate_record(value))
        self._assert_integrity(records)
        return records

    def append_envelope(self, record):
        record = validate_run_envelope(record)
        records = self.records()
        if any(item["record_type"] == "run_envelope" and item["run_id"] == record["run_id"]
               for item in records):
            _error(f"duplicate run envelope: {record['run_id']}")
        self._append(record)
        return {"status": "appended", "record": record}

    def append_policy_decision(self, record):
        record = validate_policy_decision(record)
        records = self.records()
        if not any(item["record_type"] == "run_envelope" and item["run_id"] == record["run_id"]
                   for item in records):
            _error("policy decision references an unknown run")
        if any(item.get("decision_id") == record["decision_id"] for item in records
               if item["record_type"] == "policy_decision"):
            _error(f"duplicate policy decision: {record['decision_id']}")
        if any(item.get("operation_id") == record["operation_id"] for item in records
               if item["record_type"] == "policy_decision"):
            _error(f"duplicate policy decision for operation: {record['operation_id']}")
        self._append(record)
        return {"status": "appended", "record": record}

    def append_operation(self, record):
        record = validate_operation(record)
        records = self.records()
        if not any(item["record_type"] == "run_envelope" and item["run_id"] == record["run_id"]
                   for item in records):
            _error("operation references an unknown run")
        decision = next((item for item in records
                         if item["record_type"] == "policy_decision"
                         and item["operation_id"] == record["operation_id"]), None)
        if decision is None:
            _error("operation must follow its policy decision")
        if decision["run_id"] != record["run_id"] or decision["task_id"] != record["task_id"] \
                or decision["decision_id"] != record["policy_decision_id"] \
                or any(decision[field] != record[field] for field in ("tool", "resource", "action")):
            _error("operation and policy decision correlation does not match")
        if decision["decision"] != "allow" and record["status"] == "completed":
            _error("a denied or approval-required operation cannot be completed")
        existing_operation = next((item for item in records
                                   if item["record_type"] == "operation"
                                   and item["operation_id"] == record["operation_id"]), None)
        if existing_operation is not None:
            if (existing_operation["idempotency_key"] == record["idempotency_key"]
                    and self._replay_key(existing_operation) == self._replay_key(record)):
                return {"status": "replay", "record": existing_operation}
            _error(f"duplicate operation: {record['operation_id']}")
        existing = next((item for item in records
                         if item["record_type"] == "operation"
                         and item["idempotency_key"] == record["idempotency_key"]), None)
        if existing is not None:
            if self._replay_key(existing) == self._replay_key(record):
                return {"status": "replay", "record": existing}
            _error(f"idempotency conflict: {record['idempotency_key']}")
        self._append(record)
        return {"status": "appended", "record": record}

    def _append(self, record):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(_canonical(record) + "\n")
            stream.flush()
            os.fsync(stream.fileno())

    @staticmethod
    def _replay_key(record):
        return _canonical({key: value for key, value in record.items()
                           if key not in {"operation_id", "at"}})

    @staticmethod
    def _assert_integrity(records):
        envelope_seen = False
        decisions = {}
        for index, item in enumerate(records):
            if item["record_type"] == "run_envelope":
                if envelope_seen or index != 0:
                    _error("run envelope must be the first control-plane record")
                envelope_seen = True
                continue
            if item["record_type"] == "policy_decision":
                if not envelope_seen:
                    _error("policy decision appears before the run envelope")
                if item["operation_id"] in decisions:
                    _error("control-plane log contains duplicate policy decision")
                decisions[item["operation_id"]] = item
                continue
            if not envelope_seen:
                _error("operation appears before the run envelope")
            decision = decisions.get(item["operation_id"])
            if decision is None:
                _error("operation appears before its policy decision")
            if (decision["run_id"] != item["run_id"] or decision["task_id"] != item["task_id"]
                    or decision["decision_id"] != item["policy_decision_id"]
                    or any(decision[field] != item[field] for field in ("tool", "resource", "action"))):
                _error("operation is not bound to its policy decision")
        operation_ids = [item["operation_id"] for item in records if item["record_type"] == "operation"]
        if len(operation_ids) != len(set(operation_ids)):
            _error("control-plane log contains duplicate operation_id")
        idempotency_keys = [item["idempotency_key"] for item in records if item["record_type"] == "operation"]
        if len(idempotency_keys) != len(set(idempotency_keys)):
            _error("control-plane log contains duplicate idempotency_key")


def _envelope_paths(paths):
    result = []
    for path in paths:
        safe_relative(path)
        parts = PurePosixPath(path).parts
        if (path.rstrip("/") != "/".join(parts) or path.endswith("//")
                or any(part.rstrip(" .") != part or re.search(r'[<>|"\x00-\x1f]', part)
                       or re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])", part.split(".")[0])
                       for part in parts)):
            raise ValueError("Invalid envelope allowed_paths")
        result.append(path)
    return result


def _envelope_number(value, field, minimum, maximum, nullable=False, integer=False):
    if nullable and value is None:
        return value
    types = (int,) if integer else (int, float)
    if type(value) not in types or not minimum <= value <= maximum:
        raise ValueError(f"Invalid envelope {field}")
    return value


def _envelope_identifier(value, field):
    if value is not None and (not isinstance(value, str)
                              or not re.fullmatch(r"[\w./:@+-]{1,256}", value)
                              or "://" in value):
        raise ValueError(f"Invalid envelope {field}")
    return value


class RunEnvelopes:
    """Task-scoped enforcement metadata layered on the P0 run envelope."""

    def __init__(self, root, plan, routes, timeout, *, web_search_enabled=False):
        self.path = root / "envelope.json"
        self.budget_path = root / "run-budget-contract.json"
        self.plan, self.routes, self.timeout = plan, routes, timeout
        self.tasks = {}
        self.web_search_enabled = web_search_enabled

    def build(self, state):
        run_id, base = state["run_id"], state["base"]
        if not isinstance(run_id, str) or not re.fullmatch(r"[0-9a-f]{12}", run_id):
            raise ValueError("Invalid envelope run_id")
        if not isinstance(base, str) or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", base):
            raise ValueError("Invalid envelope rollback_target")
        options = self.plan.get("control_plane", {})
        if not isinstance(options, dict) or options.keys() - {
                "data_class", "max_retries", "max_cost", "run_budget_seconds",
                "cancellation_grace_seconds"}:
            raise ValueError("Invalid control_plane options")
        data_class = options.get("data_class", "unclassified")
        if data_class not in ("unclassified", "public", "internal", "confidential", "restricted"):
            raise ValueError("Invalid envelope data_class")
        max_retries = _envelope_number(options.get("max_retries"), "max_retries", 0, 1000, True, True)
        max_cost = _envelope_number(options.get("max_cost"), "max_cost", 0, 1_000_000, True)
        timeout = _envelope_number(self.timeout, "check_timeout_seconds", 0.001, 86400)
        goal_hash, spec_hash = digest(self.plan["goal"]), digest(self.plan["spec"])
        tasks = {}
        for task in self.plan["tasks"]:
            tid = task["id"]
            route = self.routes.get(task.get("role", "implementer"), {})
            classified = state["tasks"][tid].get("route", {})
            backend = _envelope_identifier(route.get("backend", classified.get("backend")), "backend")
            worker_timeout = (route.get("worker_timeout", 900) if backend in ("codex", "hermes", "opencode", "claude")
                              else route.get("api_timeout", timeout))
            budgets = {
                "check_timeout_seconds": timeout,
                "worker_timeout_seconds": _envelope_number(worker_timeout, "worker_timeout_seconds", 0.001, 86400),
                "max_retries": max_retries,
                "max_cost": max_cost,
            }
            tasks[tid] = {
                "version": 1, "run_id": run_id, "task_id": tid,
                "goal_sha256": goal_hash, "spec_sha256": spec_hash,
                "risk_tier": task_risk_tier(self.plan, task),
                "data_class": data_class, "allowed_paths": _envelope_paths(task["paths"]),
                "allowed_tools": (sorted(schema["function"]["name"] for schema in tools_for(
                    task, web_search_enabled=self.web_search_enabled))
                                  if backend in HTTP_BACKENDS else []),
                "backend": backend, "provider": _envelope_identifier(route.get("provider"), "provider"),
                "model": _envelope_identifier(route.get("model"), "model"),
                "model_version": _envelope_identifier(route.get("model_version"), "model_version"),
                "policy_version": 1, "budgets": budgets, "rollback_target": base,
            }
        if tasks.keys() != state["tasks"].keys():
            raise ValueError("Invalid envelope task identity")
        envelope = {"version": 1, "tasks": tasks}
        budget = self.budget_contract(state)
        if budget is not None:
            envelope["run_budget"] = budget
        return envelope

    def budget_contract(self, state):
        """Bind the runner's original expiry without coupling it to task dispatch policy."""
        options = self.plan.get("control_plane", {})
        if not isinstance(options, dict):
            raise ValueError("Invalid control_plane options")
        seconds = _envelope_number(options.get("run_budget_seconds"), "run_budget_seconds",
                                   1, 604800, True)
        grace = _envelope_number(options.get("cancellation_grace_seconds"),
                                 "cancellation_grace_seconds", 0, 60, True)
        if seconds is None and grace is None:
            return None
        expires_at = None
        if seconds is not None:
            ledger = state.get("run_budget")
            if not isinstance(ledger, dict) or ledger.get("version") != 1:
                raise ValueError("Invalid or missing run budget ledger")
            expires_at = _envelope_number(ledger.get("expires_at"), "run budget expiry",
                                          0, 10_000_000_000)
            if ledger.get("run_budget_seconds") != seconds:
                raise ValueError("Run budget ledger does not match configured budget")
        return {
            "version": 1, "run_budget_seconds": seconds,
            "cancellation_grace_seconds": 5 if grace is None else grace,
            "expires_at": expires_at,
        }

    def bind_budget(self, state, *, resume):
        budget = self.budget_contract(state)
        path = self.budget_path
        if path.is_symlink():
            raise ValueError("Invalid run budget contract file")
        if budget is None:
            if path.exists():
                raise ValueError("Configured run budget contract is missing from plan")
            return
        expected = {"run_id": state["run_id"], "base": state["base"], "budget": budget}
        if not resume:
            if path.exists():
                raise ValueError("Run budget contract already exists")
            save_json(path, expected)
            return
        try:
            with path.open("rb") as stream:
                saved = json.loads(stream.read(4096))
                if stream.read(1):
                    raise ValueError("Run budget contract is too large")
        except (OSError, ValueError) as error:
            raise ValueError("Invalid or missing run budget contract") from error
        if saved != expected:
            raise ValueError("Run budget expiry or contract changed since run creation")

    def initialize(self, state, *, resume):
        flag = os.environ.get("VANGUARD_CONTROL_PLANE")
        if flag not in (None, "0", "1"):
            raise ValueError("VANGUARD_CONTROL_PLANE must be 0 or 1")
        self.bind_budget(state, resume=resume)
        if not resume:
            if flag == "1":
                saved = self.build(state)
                route_hash = digest(self.routes)
                save_json(self.path, saved)
                state["envelope_sha256"] = digest(saved)
                state["envelope_routes_sha256"] = route_hash
                self.tasks = saved["tasks"]
            return
        if "envelope_sha256" not in state:
            if flag == "1" or self.path.exists():
                raise ValueError("Control plane envelope unavailable for this legacy run")
            return
        if flag == "0":
            raise ValueError("Control plane cannot be switched off for an existing enabled run")
        try:
            if self.path.is_symlink():
                raise ValueError("Invalid control plane envelope file")
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            saved_hash = digest(saved)
        except (OSError, ValueError) as error:
            raise ValueError("Invalid or missing control plane envelope") from error
        expected = self.build(state)
        # Older enabled runs keep their original tool permissions on resume.
        # Only the two newly introduced read tools may be absent.
        if isinstance(saved, dict) and isinstance(saved.get("tasks"), dict):
            for tid, task in expected["tasks"].items():
                previous = saved["tasks"].get(tid, {})
                old_tools = previous.get("allowed_tools", []) if isinstance(previous, dict) else []
                new_tools = {"inspect_batch", "read_check_log"}
                if isinstance(old_tools, list) and not new_tools.intersection(old_tools):
                    task["allowed_tools"] = [name for name in task["allowed_tools"] if name not in new_tools]
        if saved.get("run_budget") != expected.get("run_budget"):
            raise ValueError("Run budget expiry or contract changed since run creation")
        if saved_hash != state["envelope_sha256"] or saved_hash != digest(expected):
            raise ValueError("Control plane envelope does not match run identity, scope or metadata")
        if digest(self.routes) != state.get("envelope_routes_sha256"):
            raise ValueError("Control plane envelope requires the original worker routes")
        self.tasks = saved["tasks"]
