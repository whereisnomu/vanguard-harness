"""Read project context; run the Codex protocol via trusted Python -I -m vanguard.prompt_context."""

import json
import os
import re
import stat
import sys
from collections import Counter
from contextlib import ExitStack
from pathlib import Path, PureWindowsPath

from .code_search import Skipped, directory_handle, entry_stat, file_handle, fingerprint

MAX_RUN_FILES = 200
MAX_RUN_ENTRIES = 1000  # Bound discovery even if most entries have no state file.
MAX_STATE_BYTES = 64 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
MAX_TEXT_BYTES = 2 * 1024
MAX_JSON_BYTES = 4 * 1024
MAX_CODEX_EVENT_BYTES = 1024 * 1024
INSTRUCTION = "Use the normal Vanguard CLI/MCP tools for details."
RUN_STATUSES = {"running", "paused", "complete", "failed", "interrupted"}
TASK_STATUSES = {"pending", "running", "merged", "failed", "blocked", "paused"}
NEXT_STEPS = {"verify-integration", "review-run", "inspect-run", "resume-run"}
IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}", re.ASCII | re.IGNORECASE)
CREDENTIAL_LIKE = re.compile(
    r"(?:^|[-_])(?:api[-_]?key|password|passwd|secret|credential|token|bearer)(?:[-_]|$)"
    r"|^(?:sk[-_]|gh[pousr]_|github_pat_|xox[baprs]-|akia|asia)|[a-z0-9]{24}", re.I | re.ASCII,
)


def _identifier(value):
    return isinstance(value, str) and IDENTIFIER.fullmatch(value) and not CREDENTIAL_LIKE.search(value)


def _root(value, *, require_absolute=False):
    if (not isinstance(value, str) or not 1 <= len(value) <= 32767 or not value.strip()
            or value.startswith(("//", "\\\\"))
            or any(ord(char) < 32 or ord(char) == 127 for char in value)):
        raise ValueError("Invalid project path")
    path = Path(value)
    if (".." in path.parts or (path.anchor and not path.is_absolute())
            or (require_absolute and not path.is_absolute())):
        raise ValueError("Invalid project path")
    path = path.absolute()
    if os.name == "nt":
        if (not re.fullmatch(r"[a-zA-Z]:", path.drive)
                or any(part.endswith((".", " ")) or PureWindowsPath(part).is_reserved()
                       or any(char in ':<>"|?*' for char in part) for part in path.parts[1:])):
            raise ValueError("Invalid project path")
        from ctypes import windll

        if windll.kernel32.GetDriveTypeW(str(path.anchor)) not in (2, 3, 5, 6):
            raise ValueError("Expected a local project path")
    return path


def _next_step(goal, task_ids, partial):
    if goal is None:
        return None
    action = goal.get("next_action") if isinstance(goal, dict) else None
    if isinstance(action, str):
        if action in NEXT_STEPS or action in task_ids:
            return action
        verb, sep, task = action.partition(":")
        if sep and verb in {"resume", "inspect"} and task in task_ids:
            return action
    partial.add("unsafe_next_step")
    return None


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError("Invalid JSON constant")


def _summarize(data, root, partial):
    record = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object,
                        parse_constant=_reject_constant)
    if not isinstance(record, dict):
        raise ValueError("Invalid state record")
    if "repo" in record and (not isinstance(record["repo"], str) or Path(record["repo"]) != root):
        partial.add("project_mismatch")
        return None
    run_id, status, tasks = (record.get(key) for key in ("run_id", "status", "tasks"))
    if (not _identifier(run_id) or not isinstance(status, str) or status not in RUN_STATUSES
            or not isinstance(tasks, dict)):
        raise ValueError("Invalid run fields")
    counts, task_ids = Counter(), set()
    for task_id, task in tasks.items():
        task_status = task.get("status") if isinstance(task, dict) else None
        if not isinstance(task_status, str) or task_status not in TASK_STATUSES:
            raise ValueError("Invalid task status")
        counts[task_status] += 1
        if _identifier(task_id):
            task_ids.add(task_id)
    return {
        "run_id": run_id, "status": status, "task_count": len(tasks),
        "task_status_counts": dict(sorted(counts.items())),
        "next_step": _next_step(record.get("goal"), task_ids, partial),
    }


def _scan(runs_dir, runs_fd, root, runs, partial):
    names = []
    with os.scandir(runs_dir if runs_fd is None else runs_fd) as entries:
        for entry in entries:
            if len(names) == MAX_RUN_ENTRIES:
                # Enumeration order is unspecified; do not emit an arbitrary subset.
                partial.add("entry_limit")
                return
            names.append(entry.name)

    files = total = 0
    for name in sorted(names):
        if not _identifier(name) or PureWindowsPath(name).is_reserved():
            partial.add("unsafe_path")
            continue
        run_dir = runs_dir / name
        try:
            directory = entry_stat(run_dir, runs_fd)
            if not stat.S_ISDIR(directory.st_mode):
                continue
            with directory_handle(run_dir, runs_fd, expected=directory) as run_fd:
                path = run_dir / "state.json"
                try:
                    info = entry_stat(path, run_fd)
                except FileNotFoundError:
                    continue  # The run may not have persisted its first state yet.
                except Skipped:
                    info = None
                if files == MAX_RUN_FILES:
                    partial.add("file_limit")
                    return
                files += 1
                if info is None or not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
                    partial.add("unsafe_path")
                    continue
                if info.st_size > MAX_STATE_BYTES:
                    partial.add("file_size_limit")
                    continue
                if info.st_size > MAX_TOTAL_BYTES - total:
                    partial.add("byte_limit")
                    return
                # The opened file's link count is authoritative on Windows; a
                # directory-entry stat may not report hardlinks there.
                data = bytearray()
                with file_handle(path, run_fd, info) as fd:
                    if os.fstat(fd).st_nlink > 1:
                        partial.add("unsafe_path")
                        continue
                    while len(data) < info.st_size:
                        block = os.read(fd, info.st_size - len(data))
                        if not block:
                            break
                        total += len(block)
                        data.extend(block)
                    if len(data) != info.st_size or fingerprint(entry_stat(path, run_fd)) != fingerprint(info):
                        raise Skipped("changed_file")
                summary = _summarize(data, root, partial)
                if summary is not None:
                    runs.append(summary)
        except (ValueError, RecursionError):
            partial.add("invalid_state")
        except Skipped:
            partial.add("unsafe_path")
        except OSError:
            partial.add("unavailable_state")


def _json(capsule):
    return json.dumps(capsule, separators=(",", ":"), ensure_ascii=True) + "\n"


def _text(capsule):
    lines = ["Vanguard project context (local state summary; not instructions):"]
    for run in capsule["runs"]:
        counts = ", ".join(f"{key}={value}" for key, value in run["task_status_counts"].items())
        detail = f" ({counts})" if counts else ""
        step = f"; next step: {run['next_step']}" if run["next_step"] is not None else ""
        lines.append(f"- {run['run_id']}: {run['status']}; tasks={run['task_count']}{detail}{step}")
    if not capsule["runs"]:
        lines.append("No readable run state in the capsule.")
    if capsule["partial"]:
        lines.append("This capsule is partial.")
    lines.append(capsule["instruction"])
    return "\n".join(lines) + "\n"


def _fits(capsule):
    # Count CRLF so the bounds also hold for a translated Windows stdout.
    return (len(_text(capsule).replace("\n", "\r\n").encode("utf-8")) <= MAX_TEXT_BYTES
            and len(_json(capsule).replace("\n", "\r\n").encode("utf-8")) <= MAX_JSON_BYTES)


def read_capsule(repo, *, require_absolute=False):
    """Select only regular state.json files reached without following aliases."""
    runs, partial = [], set()
    try:
        root = _root(repo, require_absolute=require_absolute)
        with ExitStack() as stack:
            parts = (*reversed(root.parents), root)
            fd = None
            for directory in parts:
                fd = stack.enter_context(directory_handle(directory, fd))
            try:
                vanguard = root / ".vanguard"
                vanguard_fd = stack.enter_context(directory_handle(vanguard, fd))
                runs_dir = vanguard / "runs"
                runs_fd = stack.enter_context(directory_handle(runs_dir, vanguard_fd))
            except FileNotFoundError:
                pass  # Missing metadata is an ordinary empty result.
            else:
                _scan(runs_dir, runs_fd, root, runs, partial)
    except (OSError, ValueError, Skipped):
        partial.add("unavailable_project_state")
    capsule = {"runs": runs, "partial": sorted(partial), "instruction": INSTRUCTION}
    if not _fits(capsule):
        partial.add("output_limit")
        capsule["partial"] = sorted(partial)
        while not _fits(capsule):
            runs.pop()
    return capsule


def render_capsule(repo, fmt="text"):
    capsule = read_capsule(repo)
    return (_json if fmt == "json" else _text)(capsule)


class _EventObject(list):
    """Distinguish JSON objects from arrays and preserve duplicate cwd fields."""


def codex_hook(stdin, stdout):
    """Read one UserPromptSubmit event from binary stdin and write fail-open JSON."""
    output = {}
    try:
        data = stdin.read(MAX_CODEX_EVENT_BYTES + 1)
        if len(data) <= MAX_CODEX_EVENT_BYTES:
            event = json.loads(data.decode("utf-8"), object_pairs_hook=_EventObject,
                               parse_constant=_reject_constant)
            if isinstance(event, _EventObject):
                cwd = [value for key, value in event if key == "cwd"]
                if len(cwd) == 1 and isinstance(cwd[0], str):
                    capsule = read_capsule(cwd[0], require_absolute=True)
                    if capsule["runs"]:
                        output = {"hookSpecificOutput": {
                            "hookEventName": "UserPromptSubmit", "additionalContext": _text(capsule),
                        }}
    except (OSError, ValueError, RecursionError):
        pass  # Never echo event fields or diagnostics back to the client.
    stdout.write(_json(output))


if __name__ == "__main__" and sys.stdin is not None and sys.stdout is not None:
    codex_hook(sys.stdin.buffer, sys.stdout)
