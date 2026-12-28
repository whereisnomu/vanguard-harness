"""Atomic intent and read-back records for actions with uncertain effects."""

import hashlib
import json
import re
import secrets
from pathlib import Path

from .app_transactions import _file_lock, _thread_lock_for
from .storage import read_json, save_json


class RecoveryBlocked(RuntimeError):
    """An action cannot safely be repeated or reconciled."""


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _revision(value):
    lengths = {"head": 40, "files_sha256": 64, "index_sha256": 64}
    if (not isinstance(value, dict) or set(value) != set(lengths)
            or any(not isinstance(value[k], str) or not re.fullmatch(r"[0-9a-f]{%d}" % n, value[k])
                   for k, n in lengths.items())):
        raise ValueError("invalid action revision")
    return dict(value)


class ActionRecoveryStore:
    """One serialized action stream. Unsettled intents require trusted read-back."""

    def __init__(self, root, key):
        if not isinstance(key, str) or not key:
            raise ValueError("action stream key is required")
        self.path = Path(root) / (_digest(key) + ".json")
        self.lock = _thread_lock_for(self.path)

    def read(self):
        return self.read_file(self.path)

    @staticmethod
    def read_file(path):
        missing = object()
        data = read_json(path, missing)
        if data is missing:
            return {"version": 1, "pending": None, "history": []}
        if (not isinstance(data, dict) or data.get("version") != 1
                or not isinstance(data.get("history"), list)
                or "pending" not in data or data.get("checksum") != _digest(
                    {k: v for k, v in data.items() if k != "checksum"})):
            raise ValueError("invalid action checkpoint")
        pending = data["pending"]
        if pending is not None:
            if not isinstance(pending, dict) or not re.fullmatch(r"[0-9a-f]{32}", pending.get("id", "")):
                raise ValueError("invalid pending action")
            _revision(pending.get("revision"))
        return data

    def _save(self, data):
        data = {k: v for k, v in data.items() if k != "checksum"}
        save_json(self.path, {**data, "checksum": _digest(data)})

    def begin(self, *, phase, revision, intent, budget, completed):
        revision = _revision(revision)
        if not isinstance(phase, str) or not phase or not isinstance(budget, dict):
            raise ValueError("invalid action context")
        if not isinstance(completed, (list, tuple)) or not all(isinstance(t, str) for t in completed):
            raise ValueError("invalid completed tasks")
        with self.lock, _file_lock(self.path):
            data = self.read()
            if data["pending"] is not None:
                raise RecoveryBlocked("An earlier action requires reconciliation")
            action = {"id": secrets.token_hex(16), "phase": phase, "revision": revision,
                      "intent_sha256": _digest(intent), "budget": budget, "completed": list(completed),
                      "next_safe_step": "reconcile-before-retry"}
            data["pending"] = action
            self._save(data)
            return action["id"]

    @staticmethod
    def matches_intent(action, intent):
        return action.get("intent_sha256") == _digest(intent)

    def _finish(self, data, status, result):
        action = data["pending"]
        if action is None:
            raise RecoveryBlocked("No pending action")
        data["history"] = [*data["history"], {**action, "status": status,
                            "result_sha256": _digest(result), "next_safe_step": "continue"}][-64:]
        data["pending"] = None
        self._save(data)

    def finish(self, action_id, result):
        with self.lock, _file_lock(self.path):
            data = self.read()
            if data["pending"] is None or data["pending"]["id"] != action_id:
                raise RecoveryBlocked("Action identity changed")
            self._finish(data, "confirmed", result)

    def reconcile(self, revision, observe):
        revision = _revision(revision)
        with self.lock, _file_lock(self.path):
            data = self.read()
            action = data["pending"]
            if action is None or action["revision"] != revision:
                raise RecoveryBlocked("Pending action revision differs")
            result = observe(dict(action))
            if not isinstance(result, dict) or result.get("status") not in ("applied", "not_applied", "unknown"):
                raise RecoveryBlocked("Invalid action read-back")
            if result["status"] == "applied" and "result" not in result:
                raise RecoveryBlocked("Applied action needs a verified result")
            if result["status"] != "unknown":
                self._finish(data, result["status"], result.get("result"))
            return result


def application_action_blocker(root):
    """Report unsettled or corrupt application journals without exposing their contents."""
    root = Path(root)
    if not root.exists():
        return None
    try:
        if root.is_symlink() or not root.is_dir():
            return {"blocker": "application_journal_invalid", "next_action": "human_review"}
        for path in root.glob("*.json"):
            if path.is_symlink() or ActionRecoveryStore.read_file(path)["pending"]:
                return {"blocker": "application_action_unsettled", "next_action": "human_review"}
    except (OSError, ValueError, TypeError, KeyError):
        return {"blocker": "application_journal_invalid", "next_action": "human_review"}
    return None
