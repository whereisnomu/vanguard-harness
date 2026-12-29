"""Durable tool boundaries and bounded handoffs between fresh model contexts."""
import hashlib
import json
import subprocess
import secrets
from pathlib import Path

from .contracts import safe_relative
from .redact import redact
from .storage import save_json, write_bytes


REDACTED_TOOL_ARGUMENTS = '{"_vanguard_redacted":true}'
HANDOFF_DEFAULTS = {"recent_actions": 8, "recent_failures": 6, "observed_files": 24}


def handoff_policy(settings):
    settings = {} if settings is None else settings
    bounds = {"recent_actions": 32, "recent_failures": 16, "observed_files": 64}
    if not isinstance(settings, dict) or set(settings) - set(bounds):
        raise ValueError("Invalid handoff policy")
    if any(type(n) is not int or not 0 <= n <= bounds[key] for key, n in settings.items()):
        raise ValueError("Handoff limits must be bounded non-negative integers")
    return {**HANDOFF_DEFAULTS, **settings}


def _tail(items, count):
    return items[-count:] if count else []


def redact_tool_calls(value, names):
    if isinstance(value, dict):
        clean = {key: redact_tool_calls(item, names) for key, item in value.items()}
        function = value.get("function")
        if (isinstance(function, dict)
                and any(function.get("name") == name for name in names)):
            clean["function"]["arguments"] = REDACTED_TOOL_ARGUMENTS
        return clean
    if isinstance(value, list):
        return [redact_tool_calls(item, names) for item in value]
    return value


def redact_reframe_calls(value):
    return redact_tool_calls(value, {"reframe"})


class WorkPaused(RuntimeError):
    """Progress is durable and the same attempt can be continued with resume."""

    def __init__(self, message, *, reason_code=None):
        super().__init__(message)
        self.reason_code = reason_code


class UncertainAction(RuntimeError):
    """A process died during a check; its external effects cannot be inferred safely."""


def checkpoint_path(root, task_id, attempt):
    return Path(root) / "checkpoints" / f"{task_id}-{attempt}" / "state.json"


def digest(path):
    path = Path(path)
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def clean_result(value):
    if isinstance(value, dict):
        return {key: clean_result(item) for key, item in value.items()}
    if isinstance(value, list):
        return [clean_result(item) for item in value]
    return redact(value)


class Session:
    def __init__(self, task, directory, context, seed):
        self.task = task
        self.directory = Path(directory).resolve()
        self.cancel = context.get("cancel")
        self.reconcile_action = context.get("reconcile_action")
        self.recovery_context = context.get("recovery_context", lambda: {})
        self.path = checkpoint_path(context["run_dir"], task["id"], context.get("attempt", 1))
        self.root = self.path.parent
        self.spec_sha256 = hashlib.sha256(context["spec"].encode()).hexdigest()
        self.handoff_policy = handoff_policy(context.get("handoff_policy"))
        signature = hashlib.sha256(json.dumps({"task": task, "spec": context["spec"]},
                                              sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
            if self.data["fingerprint"] != signature or self.data["directory"] != str(self.directory):
                raise ValueError("Checkpoint does not belong to this task/worktree")
            if self.data.get("handoff_policy", HANDOFF_DEFAULTS) != self.handoff_policy:
                raise ValueError("Checkpoint handoff policy changed")
            self.verify_specification()
        else:
            self.data = {"version": 1, "fingerprint": signature, "directory": str(self.directory),
                         "task_id": task["id"], "phase": "active", "session": 1, "window_turns": 0,
                         "messages": seed, "events": [], "usage": [], "pending": [], "inflight": None,
                         "files": {}, "notes": {}, "stagnant_sessions": 0, "progress_signature": None,
                         "generation": 0, "tool_failures": 0, "preflight_failures": 0, "result": None}
            self.data["handoff_policy"] = self.handoff_policy
            write_bytes(self.root / "SPEC.md", context["spec"].encode())
            self.save()

    def verify_specification(self):
        path = self.root / "SPEC.md"
        if not path.is_file() or digest(path) != self.spec_sha256:
            raise ValueError("Checkpoint specification is missing or changed")

    def save(self):
        self.save_state(self.data)
        text = (f"# Task {self.data['task_id']}\n\nPhase: {self.data['phase']}\n"
                f"Context session: {self.data['session']}\nWorktree: {self.directory}\n\n"
                "## Progress notes (agent observations, verify against files)\n\n"
                + json.dumps(self.data["notes"], ensure_ascii=False, indent=2)
                + "\n\n## Observed files\n\n" + "\n".join(self.data["files"])
                + "\n\nFull actions: journal.jsonl. Previous windows: windows/.\n")
        write_bytes(self.root / "CHECKPOINT.md", text.encode())

    def save_state(self, data):
        save_json(self.path, redact_reframe_calls(data))

    @property
    def reframe_required(self):
        return self.data.get("check_loop", {}).get("required", False)

    def record_check(self, before, after, result):
        if self.reframe_required:
            return
        previous = self.data.pop("check_loop", None)
        if result is None or result["code"] == 0 or before is None or before != after:
            return
        failure = fingerprint([result["argv"], result["code"], result["timeout"], result["output"], after])
        self.data["check_loop"] = {"required": True} if previous == {"failure": failure} else {"failure": failure}

    def save_reframe(self, args):
        accepted = {"accepted_sha256": fingerprint(args)}
        if not self.reframe_required:
            if self.data.get("check_loop") == accepted:
                # Recovery can replay the intent if the process stopped after commit.
                return
            raise ValueError("No repeated check failure requires reframe")
        # state.json is the authoritative atomic checkpoint. CHECKPOINT.md is a
        # derived view of notes/files and does not change in this transition.
        self.save_state({**self.data, "check_loop": accepted})
        self.data["check_loop"] = accepted

    def track(self, relative):
        safe_relative(relative)
        path = (self.directory / relative).resolve()
        if not path.is_relative_to(self.directory):
            raise ValueError("Checkpoint file outside worktree")
        self.data["files"][relative] = digest(path)

    def verify_files(self):
        for relative, expected in self.data["files"].items():
            path = (self.directory / relative).resolve()
            if not path.is_relative_to(self.directory) or digest(path) != expected:
                raise ValueError(f"Checkpoint conflict: file changed outside the recorded tools: {relative}")

    def journal(self, value):
        with (self.root / "journal.jsonl").open("a", encoding="utf-8") as out:
            entry = redact_tool_calls(value, {"reframe", "web_search"})
            out.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def start_tool(self, call, before=None, after=None):
        self.data["inflight"] = {"call": call, "before": before, "after": after}
        name = call["function"]["name"]
        if name in ("write_file", "edit_file", "run_check"):
            revision = self._recovery_revision()
            context = self.recovery_context()
            self.data["inflight"]["recovery"] = {
                "version": 1, "id": secrets.token_hex(16), "phase": name, "revision": revision,
                "intent_sha256": fingerprint(call), "before_sha256": before, "after_sha256": after,
                "budget": context.get("budget", {}), "completed": context.get("completed", []),
                "next_safe_step": "reconcile-before-retry",
            }
        self.save()
        self.journal({"phase": "intent", "session": self.data["session"], "call": call})

    def compact_read(self, event, content, call_id):
        data = self.data
        value = event["result"]
        if event["error"] or not isinstance(value, dict) or not self.path.is_file():
            return content
        if event["tool"] == "search_code":
            allowed = {"complete", "reasons", "matches", "entries", "files", "bytes_read"}
            if value.get("complete") is not True or value.get("reasons") != [] or value.keys() - allowed:
                return content
        elif (event["args"].get("document") != "spec" or "content" not in value
              or value.keys() - {"content", "start_line", "end_line", "more", "next_column"}):
            return content
        key = fingerprint([str(self.root.resolve()), str(self.directory), data["fingerprint"],
                           data["session"], data["generation"], data["files"], event])
        messages = data["messages"]
        for index in range(len(data["events"]) - 2, -1, -1):
            previous = data["events"][index]
            if previous.get("read_key") != key:
                continue
            position = previous.get("message_index")
            if (type(position) is int and 0 <= position < len(messages)
                    and previous.get("call_id") and previous.get("result") == value
                    and messages[position].get("tool_call_id") == previous["call_id"]
                    and messages[position].get("content") == content):
                ref = json.dumps({"already_in_context": True, "tool_call_id": previous["call_id"],
                                  "evidence": f"state.json#/events/{index}/result"})
                if len(ref) < len(content):
                    return ref
            break
        event.update(read_key=key, message_index=len(messages), call_id=call_id)
        return content

    def _recovery_revision(self):
        from .evaluation import revision

        if not (self.directory / ".git").exists():
            return None
        try:
            return revision(self.directory)
        except (OSError, ValueError, subprocess.SubprocessError):
            return None

    def _record_recovery(self, status, result):
        inflight = self.data.get("inflight") or {}
        action = inflight.get("recovery")
        if action is not None:
            history = self.data.setdefault("recovery_history", [])
            history.append({**action, "status": status, "result_sha256": fingerprint(result),
                            "next_safe_step": "continue"})
            self.data["recovery_history"] = history[-64:]

    def finish_tool(self, call, value, error=False, args=None):
        name = call["function"]["name"]
        if name in ("search_code", "read_file", "read_context", "inspect_batch"):
            value = clean_result(value)
            args = clean_result(args)
        event = {"tool": name, "error": error, "result": value, "args": args or {}}
        if not error and name in ("write_file", "edit_file"):
            self.data["generation"] = self.data.get("generation", 0) + 1
        if not error and name == "run_check" and isinstance(value, dict) and value.get("code") == 0:
            event["checked_generation"] = self.data.get("generation", 0)
        self.data["events"].append(event)
        limit = 48000 if name == "modern_web_guidance" else 16000
        content = json.dumps(value, ensure_ascii=False)
        if len(content) > limit:
            content = content[:limit] + "\n[tool result truncated by harness]"
        elif name in ("search_code", "read_context"):
            content = self.compact_read(event, content, call["id"])
        self.data["messages"].append({"role": "tool", "tool_call_id": call["id"], "content": content})
        if error:
            self.data["tool_failures"] += 1
        if self.data["pending"]:
            self.data["pending"].pop(0)
        self._record_recovery("confirmed", value)
        self.data["inflight"] = None
        self.save()
        self.journal({"phase": "result", "session": self.data["session"], **event})

    def checks_current(self, count):
        if count < 1:
            return False
        self.verify_files()
        passed = {e.get("args", {}).get("index"): e.get("checked_generation")
                  for e in self.data["events"] if e["tool"] == "run_check" and not e["error"]
                  and isinstance(e["result"], dict) and e["result"].get("code") == 0}
        generation = self.data.get("generation", 0)
        return all(passed.get(index) == generation for index in range(count))

    def recover(self):
        """Reconcile known file writes and preserve uncertainty for other effects."""
        pending = self.data["inflight"]
        if pending:
            call = pending["call"]
            name = call["function"]["name"]
            accepted = self.data.get("check_loop", {})
            saved_hash = accepted.get("accepted_sha256")
            if name == "run_check":
                action = pending.get("recovery")
                current = self._recovery_revision()
                if (not action or not current or action.get("revision") != current
                        or self.reconcile_action is None):
                    raise UncertainAction("Interrupted run_check has unknown outcome; inspect it before retrying")
                observed = self.reconcile_action(self.directory, dict(action), call)
                if self._recovery_revision() != current or not isinstance(observed, dict):
                    raise UncertainAction("Interrupted check could not be reconciled")
                if observed.get("status") == "applied" and isinstance(observed.get("result"), dict):
                    args = json.loads(call["function"]["arguments"])
                    self.finish_tool(call, observed["result"], args=args)
                elif observed.get("status") == "not_applied":
                    self._record_recovery("not_applied", observed)
                else:
                    raise UncertainAction("Interrupted check remains unknown")
            elif (name == "reframe" and call["function"]["arguments"] == REDACTED_TOOL_ARGUMENTS
                    and set(accepted) == {"accepted_sha256"} and isinstance(saved_hash, str)
                    and len(saved_hash) == 64 and all(c in "0123456789abcdef" for c in saved_hash)):
                # The atomic checkpoint already committed the reframe. Record its result
                # without reconstructing or executing the redacted arguments.
                self.finish_tool(call, {"saved": True, "recovered": True})
            elif name not in ("write_file", "edit_file", "read_file", "list_files", "search_code"):
                raise UncertainAction(f"Interrupted {name} has unknown outcome; inspect it before retrying")
            if name in ("write_file", "edit_file"):
                args = json.loads(call["function"]["arguments"])
                safe_relative(args["path"])
                path = (self.directory / args["path"]).resolve()
                if not path.is_relative_to(self.directory):
                    raise ValueError("Unsafe pending write path")
                current = digest(path)
                expected = pending.get("after")
                if expected is None and name == "write_file" and isinstance(args.get("content"), str):
                    expected = hashlib.sha256(args["content"].encode()).hexdigest()
                if expected is None:
                    raise UncertainAction(f"Interrupted {name} has no expected content; inspect it before retrying")
                if current == expected:
                    self.track(args["path"])
                    self.finish_tool(call, {"written" if name == "write_file" else "edited": args["path"],
                                            "recovered": True}, args=args)
                elif current != pending["before"]:
                    raise ValueError("Pending write conflicts with current file content")
                else:
                    self._record_recovery("not_applied", {"path_sha256": current})
            self.data["inflight"] = None
        self.verify_files()
        self.data["phase"] = "active" if self.data["phase"] == "paused" else self.data["phase"]
        self.save()

    def progress(self, args):
        for key in ("done", "next_step"):
            if not isinstance(args.get(key), str) or len(args[key]) > 1800:
                raise ValueError(f"{key} must be text up to 1800 characters")
        for key in ("decisions", "open_questions"):
            value = args.get(key, [])
            if not isinstance(value, list) or len(value) > 8 or any(
                    not isinstance(x, str) or len(x) > 500 for x in value):
                raise ValueError(f"{key} must be up to eight short strings")
        self.data["notes"] = args
        return {"saved": True, "next_step": args["next_step"]}

    def handoff(self):
        recent = []
        for e in _tail(self.data["events"], self.handoff_policy["recent_actions"]):
            value = e["result"]
            recent.append({"tool": e["tool"], "error": e["error"], "path": e.get("args", {}).get("path"),
                           "query": (e.get("args", {}).get("query", "")[:240]
                                     if e["tool"] == "modern_web_guidance" else None),
                           "code": value.get("code") if isinstance(value, dict) else None,
                           "observation": str(value)[-240:]})
        failures = []
        for e in self.data["events"]:
            if e["error"]:
                args = {key: value[:300] if isinstance(value, str) else value
                        for key, value in e.get("args", {}).items()
                        if key not in ("content", "old_text", "new_text")}
                failures.append({"tool": e["tool"], "args": args,
                                 "error": str(e["result"])[:500]})
        return {"context_session": self.data["session"], "notes": self.data["notes"],
                "immutable_facts": {
                    "spec_sha256": self.spec_sha256,
                    "spec_ref": "read_context(document='spec')",
                    "observed_files": [
                        {"path": path, "observation_sha256": fingerprint(observed)}
                        for path, observed in _tail(list(self.data["files"].items()),
                                                    self.handoff_policy["observed_files"])
                    ],
                    "evidence_ref": "journal.jsonl",
                },
                **({"reframe_required": True} if self.reframe_required else {}),
                "assigned_task": {"id": self.task["id"], "title": self.task["title"],
                                  "writable_paths": self.task["paths"]},
                "recent_failures": _tail(failures, self.handoff_policy["recent_failures"]),
                "observed_files": _tail(list(self.data["files"]), self.handoff_policy["observed_files"]),
                "recent_actions": recent,
                "omitted": {"actions": len(self.data["events"]) - len(recent),
                            "failures": max(0, len(failures) - self.handoff_policy["recent_failures"]),
                            "files": max(0, len(self.data["files"]) - self.handoff_policy["observed_files"])},
                "instructions": "Continue only the assigned task in the same worktree. Its writable paths are "
                "the exclusive scope; use no files from sibling tasks. If a retrieved Modern Web Guidance guide "
                "did not fit the last context window, retrieve the same guide ID again from the local npm cache. "
                "Recent failed actions must not be repeated "
                "unless the arguments or observed state change. Inspect existing files before editing. "
                "Use read_context to retrieve full specification/progress/history. Earlier checks are "
                "observations, not acceptance of the current files; rerun checks before finishing."}

    def rollover(self, seed, reason):
        if self.data["pending"]:
            raise RuntimeError("Cannot change context inside a tool batch")
        observed = {"files": self.data["files"], "actions": sorted({
            json.dumps({"tool": e["tool"], "args": {k: v for k, v in e.get("args", {}).items()
                        if k != "content"}, "code": e["result"].get("code") if isinstance(e["result"], dict) else None},
                       sort_keys=True) for e in self.data["events"]
                        if e["tool"] != "save_progress" and not (
                            e["tool"] == "read_context" and e.get("args", {}).get("document") == "progress")})}
        signature = hashlib.sha256(json.dumps(observed, sort_keys=True).encode()).hexdigest()
        self.data["stagnant_sessions"] = (self.data["stagnant_sessions"] + 1
                                          if signature == self.data["progress_signature"] else 0)
        self.data["progress_signature"] = signature
        save_json(self.root / "windows" / f"{self.data['session']:06}.json",
                  redact_reframe_calls(self.data["messages"]))
        self.data["session"] += 1
        self.data["window_turns"] = 0
        self.data["messages"] = seed + [{"role": "user", "content":
            "Durable handoff (observations; original task remains authoritative):\n"
            + json.dumps(self.handoff(), ensure_ascii=False)}]
        from .steering import restore
        restore(self)
        self.data["last_rollover_reason"] = reason
        self.save()
        self.journal({"phase": "context_rollover", "session": self.data["session"], "reason": reason})
        if self.data["stagnant_sessions"] >= 2:
            self.pause("No observed progress across repeated contexts; inspect the task before continuing")

    def pause(self, reason):
        self.data.update(phase="paused", pause_reason=reason)
        self.save()
        reason_code = None
        if self.cancel is not None and self.cancel.is_set():
            reason_code = "user_pause"
        elif any(marker in reason.casefold() for marker in (
                "budget", "context", "session", "stagnation", "progress")):
            reason_code = "budget_or_stagnation"
        raise WorkPaused(reason, reason_code=reason_code)
