"""Durable journal for narrowly scoped external application setting changes."""

from __future__ import annotations

import hashlib
import json
import math
import os
import threading
from contextlib import contextmanager
from pathlib import Path

from .storage import write_bytes

_VERSION = 1
_MAX_TRANSACTIONS = 64
_MAX_JOURNAL_BYTES = 65536
_STATUSES = {"planned", "applied", "verified", "unknown", "rolled_back", "conflict"}
_LOCKS_GUARD = threading.Lock()
_LOCKS: dict[str, threading.RLock] = {}


def _thread_lock_for(path: Path) -> threading.RLock:
    key = str(path.resolve())
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


@contextmanager
def _file_lock(path: Path):
    lock_path = Path(f"{path}.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    if lock_path.is_symlink():
        raise ValueError("transaction lock cannot be a symlink")
    with lock_path.open("a+b") as stream:
        stream.seek(0)
        if os.name == "nt":
            import msvcrt

            # Windows permits locking beyond EOF. Writing an initial byte races
            # with another process that may already hold this byte-range lock.
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def _text(value, label: str, limit: int) -> str:
    if (not isinstance(value, str) or not value or len(value) > limit
            or any(ord(char) < 32 for char in value)):
        raise ValueError(f"invalid {label}")
    return value


def _safe_value(value, depth: int = 0):
    if depth > 8:
        raise ValueError("transaction value is too deeply nested")
    if value is None or type(value) in (bool, int):
        return value
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("transaction numbers must be finite")
        return value
    if isinstance(value, str):
        if len(value) > 256 or any(ord(char) < 32 for char in value):
            raise ValueError("transaction string value is not safe")
        return value
    if isinstance(value, list) and len(value) <= 32:
        return [_safe_value(item, depth + 1) for item in value]
    if isinstance(value, dict) and len(value) <= 32:
        result = {}
        for key, item in value.items():
            if (not isinstance(key, str) or not key or len(key) > 64
                    or any(ord(char) < 32 for char in key)):
                raise ValueError("transaction object key is not safe")
            result[key] = _safe_value(item, depth + 1)
        return result
    raise ValueError("transaction value must be bounded JSON data")


def _hash(value) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class AppTransactionJournal:
    """Store safe intent and reconcile uncertain application setting changes."""

    def __init__(self, path):
        self.path = Path(path)
        self._thread_lock = _thread_lock_for(self.path)

    @contextmanager
    def _locked(self):
        with self._thread_lock, _file_lock(self.path):
            yield

    @staticmethod
    def _identity(adapter, target: str) -> tuple[str, str, str]:
        name = _text(getattr(adapter, "name", None), "adapter name", 128)
        version = _text(getattr(adapter, "version", None), "adapter version", 64)
        target = _text(target, "transaction target", 256)
        return name, version, target

    @staticmethod
    def _operation_id(operation_id: str) -> str:
        return _text(operation_id, "operation_id", 128)

    def _read(self) -> dict:
        if self.path.is_symlink():
            raise ValueError("transaction journal cannot be a symlink")
        if not self.path.exists():
            return {"version": _VERSION, "transactions": []}
        if self.path.stat().st_size > _MAX_JOURNAL_BYTES:
            raise ValueError("transaction journal exceeds size limit")
        try:
            record = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            raise ValueError("invalid transaction journal") from None
        if (not isinstance(record, dict) or record.get("version") != _VERSION
                or not isinstance(record.get("transactions"), list)
                or len(record["transactions"]) > _MAX_TRANSACTIONS):
            raise ValueError("invalid transaction journal")
        for item in record["transactions"]:
            if not isinstance(item, dict) or item.get("version") != _VERSION:
                raise ValueError("invalid transaction journal entry")
            if item.get("status") not in _STATUSES:
                raise ValueError("invalid transaction status")
            _text(item.get("operation_id"), "operation_id", 128)
            _text(item.get("adapter"), "adapter name", 128)
            _text(item.get("adapter_version"), "adapter version", 64)
            _text(item.get("target"), "transaction target", 256)
            _safe_value(item.get("before"))
            _safe_value(item.get("intent"))
            if item.get("after") is not None:
                _safe_value(item["after"])
        identifiers = [item["operation_id"] for item in record["transactions"]]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("duplicate operation_id in transaction journal")
        return record

    def _save(self, record: dict) -> None:
        if self.path.is_symlink():
            raise ValueError("transaction journal cannot be a symlink")
        payload = (json.dumps(record, ensure_ascii=False, sort_keys=True,
                              separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
        if len(payload) > _MAX_JOURNAL_BYTES:
            raise ValueError("transaction journal exceeds size limit")
        write_bytes(self.path, payload)

    def _find(self, record: dict, operation_id: str) -> dict | None:
        matches = [item for item in record["transactions"] if item["operation_id"] == operation_id]
        if len(matches) > 1:
            raise ValueError("duplicate operation_id in transaction journal")
        return dict(matches[0]) if matches else None

    @staticmethod
    def _assert_identity(transaction: dict, adapter, target: str) -> tuple[str, str, str]:
        identity = AppTransactionJournal._identity(adapter, target)
        stored = (transaction["adapter"], transaction["adapter_version"], transaction["target"])
        if identity != stored:
            raise ValueError("transaction adapter or target identity mismatch")
        return identity

    @staticmethod
    def _assert_intent(transaction: dict, value) -> None:
        if _hash(_safe_value(value)) != transaction["intent_hash"]:
            raise ValueError("operation_id is already bound to different intent")

    def _store(self, record: dict, transaction: dict) -> dict:
        operation_id = transaction["operation_id"]
        for index, item in enumerate(record["transactions"]):
            if item["operation_id"] == operation_id:
                record["transactions"][index] = transaction
                self._save(record)
                return dict(transaction)
        raise KeyError(operation_id)

    def _finish(self, record: dict, transaction: dict, status: str, result: str, after) -> dict:
        updated = dict(transaction)
        updated.update({"status": status, "result": result, "after": after,
                        "after_hash": _hash(after) if after is not None else None})
        return self._store(record, updated)

    def _plan_locked(self, adapter, target: str, operation_id: str, value) -> dict:
        name, version, target = self._identity(adapter, target)
        operation_id = self._operation_id(operation_id)
        intent = _safe_value(value)
        record = self._read()
        existing = self._find(record, operation_id)
        if existing is not None:
            if (existing["adapter"], existing["adapter_version"], existing["target"]) != (name, version, target):
                raise ValueError("operation_id is already bound to a different target")
            self._assert_intent(existing, intent)
            return existing
        if len(record["transactions"]) >= _MAX_TRANSACTIONS:
            raise ValueError("transaction journal is full")
        active = next((item for item in record["transactions"]
                       if item["target"] == target and item["status"] in
                       {"planned", "unknown", "applied", "verified"}), None)
        if active is not None:
            raise RuntimeError("target already has an active transaction")
        before = _safe_value(adapter.read(target))
        transaction = {
            "version": _VERSION,
            "operation_id": operation_id,
            "adapter": name,
            "adapter_version": version,
            "target": target,
            "before": before,
            "before_hash": _hash(before),
            "intent": intent,
            "intent_hash": _hash(intent),
            "result": None,
            "after": None,
            "after_hash": None,
            "status": "planned",
        }
        record["transactions"].append(transaction)
        self._save(record)
        return dict(transaction)

    def inspect(self, *, adapter, target: str) -> dict:
        identity = self._identity(adapter, target)
        with self._locked():
            return {"adapter": identity[0], "adapter_version": identity[1], "target": identity[2],
                    "value": _safe_value(adapter.read(target))}

    def plan(self, *, operation_id: str, adapter, target: str, value) -> dict:
        with self._locked():
            return self._plan_locked(adapter, target, operation_id, value)

    def apply(self, *, operation_id: str, adapter, target: str, value) -> dict:
        name, version, target = self._identity(adapter, target)
        operation_id = self._operation_id(operation_id)
        intent = _safe_value(value)
        with self._locked():
            record = self._read()
            transaction = self._find(record, operation_id)
            if transaction is None:
                transaction = self._plan_locked(adapter, target, operation_id, intent)
                record = self._read()
            else:
                if (transaction["adapter"], transaction["adapter_version"], transaction["target"]) != (name, version, target):
                    raise ValueError("operation_id is already bound to a different target")
                self._assert_intent(transaction, intent)
            status = transaction["status"]
            if status in {"rolled_back", "conflict"}:
                return transaction
            observed = _safe_value(adapter.read(target))
            observed_hash = _hash(observed)
            if status in {"applied", "verified"}:
                if observed_hash == transaction["intent_hash"]:
                    return transaction
                return self._finish(record, transaction, "conflict", "target_changed_after_apply", observed)
            if observed_hash == transaction["intent_hash"]:
                return self._finish(record, transaction, "applied", "reconciled_intent", observed)
            if observed_hash != transaction["before_hash"]:
                return self._finish(record, transaction, "conflict", "target_changed_before_apply", observed)
            if status == "unknown":
                transaction = self._finish(record, transaction, "planned", "reconciled_before_retry", observed)
                record = self._read()
            elif status != "planned":
                raise ValueError("transaction is not in an applicable state")
            try:
                adapter.write(target, intent, expected=transaction["before"])
                after = _safe_value(adapter.read(target))
            except Exception:
                return self._finish(record, transaction, "unknown", "write_outcome_unknown", None)
            if _hash(after) == transaction["intent_hash"]:
                return self._finish(record, transaction, "applied", "read_back_matches_intent", after)
            if _hash(after) == transaction["before_hash"]:
                return self._finish(record, transaction, "unknown", "write_did_not_change_target", after)
            return self._finish(record, transaction, "conflict", "target_changed_during_apply", after)

    def verify(self, *, operation_id: str, adapter, target: str) -> dict:
        operation_id = self._operation_id(operation_id)
        with self._locked():
            record = self._read()
            transaction = self._find(record, operation_id)
            if transaction is None:
                raise KeyError(operation_id)
            self._assert_identity(transaction, adapter, target)
            observed = _safe_value(adapter.read(target))
            if (transaction["status"] in {"applied", "verified", "unknown"}
                    and _hash(observed) == transaction["intent_hash"]):
                return self._finish(record, transaction, "verified", "read_back_matches_intent", observed)
            return self._finish(record, transaction, "conflict", "verification_mismatch", observed)

    def _reconcile_locked(self, record: dict, transaction: dict, adapter, target: str) -> dict:
        self._assert_identity(transaction, adapter, target)
        observed = _safe_value(adapter.read(target))
        observed_hash = _hash(observed)
        if transaction["status"] == "rolled_back" and observed_hash == transaction["before_hash"]:
            return self._finish(record, transaction, "rolled_back", "rollback_reconciled", observed)
        if observed_hash == transaction["intent_hash"]:
            status = "verified" if transaction["status"] == "verified" else "applied"
            return self._finish(record, transaction, status, "reconciled_intent", observed)
        if observed_hash == transaction["before_hash"]:
            return self._finish(record, transaction, "planned", "reconciled_before", observed)
        return self._finish(record, transaction, "conflict", "reconciled_external_value", observed)

    def reconcile(self, *, operation_id: str, adapter, target: str) -> dict:
        operation_id = self._operation_id(operation_id)
        with self._locked():
            record = self._read()
            transaction = self._find(record, operation_id)
            if transaction is None:
                raise KeyError(operation_id)
            return self._reconcile_locked(record, transaction, adapter, target)

    def rollback(self, *, operation_id: str, adapter, target: str) -> dict:
        operation_id = self._operation_id(operation_id)
        with self._locked():
            record = self._read()
            transaction = self._find(record, operation_id)
            if transaction is None:
                raise KeyError(operation_id)
            self._assert_identity(transaction, adapter, target)
            if transaction["status"] == "unknown":
                transaction = self._reconcile_locked(record, transaction, adapter, target)
                record = self._read()
            if transaction["status"] == "rolled_back":
                return transaction
            observed = _safe_value(adapter.read(target))
            observed_hash = _hash(observed)
            if transaction["status"] == "planned" and observed_hash == transaction["before_hash"]:
                return self._finish(record, transaction, "rolled_back", "nothing_to_undo", observed)
            if (transaction["status"] not in {"applied", "verified"}
                    or observed_hash != transaction["intent_hash"]):
                return self._finish(record, transaction, "conflict", "rollback_target_changed", observed)
            try:
                adapter.write(target, transaction["before"], expected=transaction["intent"])
                after = _safe_value(adapter.read(target))
            except Exception:
                return self._finish(record, transaction, "unknown", "rollback_outcome_unknown", None)
            if _hash(after) == transaction["before_hash"]:
                return self._finish(record, transaction, "rolled_back", "rollback_read_back_matches_before", after)
            if _hash(after) == transaction["intent_hash"]:
                return self._finish(record, transaction, "unknown", "rollback_did_not_change_target", after)
            return self._finish(record, transaction, "conflict", "rollback_read_back_conflict", after)
