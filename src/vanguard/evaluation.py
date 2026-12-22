"""Metadata-only evaluation records for controller observations."""
import hashlib
import json
import os
import re
import stat
import subprocess
import time
from pathlib import Path

from .process import background_process_kwargs
from .sessions import WorkPaused
from .storage import save_json


def git_bytes(directory, *args):
    return subprocess.run(
        ["git", "--no-optional-locks", *args], cwd=directory, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120, check=True,
        **background_process_kwargs(),
    ).stdout


def is_link(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


_REVISION_FIELDS = ("head", "index_sha256", "files_sha256")


def _file_entry(directory, name):
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts or relative.drive:
        raise ValueError("Invalid Git path in evaluation snapshot")
    path = directory
    try:
        for part in relative.parts[:-1]:
            path /= part
            if is_link(path.lstat()):
                raise ValueError("Evaluation snapshot crosses a linked directory")
        path /= relative.name
        info = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return (name, "missing", None)
    if is_link(info):
        if not stat.S_ISLNK(info.st_mode):
            raise ValueError("Evaluation snapshot crosses a reparse point")
        entry = ("symlink", hashlib.sha256(os.fsencode(os.readlink(path))).hexdigest())
    elif stat.S_ISREG(info.st_mode):
        with path.open("rb") as stream:
            entry = (info.st_mode & 0o777, hashlib.file_digest(stream, "sha256").hexdigest())
    else:
        raise ValueError("Unsupported tracked file type in evaluation snapshot")
    return (name, *entry)


def revision(directory, *, ignored_paths=()):
    """Fingerprint Git-visible files and optionally ignored files under declared paths."""
    directory = Path(directory)
    head = git_bytes(directory, "rev-parse", "HEAD").decode("ascii").strip()
    index = git_bytes(directory, "ls-files", "--stage", "-z")
    names = git_bytes(directory, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
    gitlinks = {record.split(b"\t", 1)[1].decode("utf-8") for record in index.split(b"\0")
                if record.startswith(b"160000 ")}
    files = [(raw.decode("utf-8"), "gitlink", None) if raw.decode("utf-8") in gitlinks
             else _file_entry(directory, raw.decode("utf-8"))
             for raw in sorted(set(names.split(b"\0")) - {b""})]
    result = {"head": head, "index_sha256": hashlib.sha256(index).hexdigest(),
              "files_sha256": hashlib.sha256(json.dumps(files).encode()).hexdigest()}
    if ignored_paths:
        scoped_paths = []
        for value in ignored_paths:
            if (not isinstance(value, str) or not value or "\\" in value or ":" in value
                    or value.startswith("/") or ".." in Path(value).parts
                    or any(char in value for char in "*?[]\x00\n\r")
                    or str(Path(value)) == "."
                    or any(part.casefold() == ".git" for part in Path(value).parts)):
                raise ValueError("Invalid declared path for ignored-file fingerprint")
            scoped_paths.append(value)
        visible = {raw.decode("utf-8") for raw in names.split(b"\0") if raw}
        scoped_names = set()

        def add_untracked(candidate):
            name = candidate.relative_to(directory).as_posix()
            if name not in visible:
                scoped_names.add(name)

        def fail_walk(error):
            raise error

        for value in sorted(set(scoped_paths)):
            relative = Path(value.rstrip("/"))
            scope = directory / relative
            parent = directory
            missing_parent = False
            for part in relative.parts[:-1]:
                parent /= part
                try:
                    parent_info = parent.lstat()
                except FileNotFoundError:
                    missing_parent = True
                    break
                if is_link(parent_info):
                    raise ValueError("Ignored-file fingerprint crosses a linked directory")
            if missing_parent:
                continue
            try:
                info = scope.lstat()
            except FileNotFoundError:
                continue
            if is_link(info):
                raise ValueError("Ignored-file fingerprint crosses a linked path")
            elif stat.S_ISREG(info.st_mode):
                add_untracked(scope)
            elif stat.S_ISDIR(info.st_mode):
                for current, child_dirs, child_files in os.walk(scope, topdown=True,
                                                                 followlinks=False, onerror=fail_walk):
                    current_path = Path(current)
                    for child_name in list(child_dirs):
                        child = current_path / child_name
                        child_info = child.lstat()
                        if is_link(child_info):
                            child_dirs.remove(child_name)
                            raise ValueError("Ignored-file fingerprint crosses a linked path")
                    for child_name in child_files:
                        child = current_path / child_name
                        if is_link(child.lstat()):
                            raise ValueError("Ignored-file fingerprint crosses a linked path")
                        add_untracked(child)
            else:
                raise ValueError("Unsupported file type in ignored-file fingerprint")
        ignored_files = [_file_entry(directory, name) for name in sorted(scoped_names)]
        payload = {"paths": sorted(set(scoped_paths)), "files": ignored_files}
        result["ignored_scope_sha256"] = hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return result


def selection_metadata(selection):
    """Use opaque identifiers for configurable strings that may contain credentials."""
    return {
        key: hashlib.sha256(value.encode()).hexdigest() if isinstance(value, str) else None
        for key in ("profile", "backend", "model", "reasoning_effort")
        for value in (selection.get(key),)
    }


class RevisionChanged(ValueError):
    def __init__(self, message, result):
        super().__init__(message)
        self.result = result


class Evaluation:
    def __init__(self, root, run_id):
        self.root = root
        self.run_id = run_id

    def read(self, task_id, attempt):
        if task_id is not None and (
            not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", task_id)
            or type(attempt) is not int or attempt < 1
        ):
            raise ValueError("Invalid evaluation attempt identity")
        relative = Path("evaluation") / task_id / f"{attempt}.json" if task_id else Path("evaluation/run.json")
        path = self.root
        for part in relative.parts:
            path /= part
            try:
                linked = is_link(path.lstat())
            except FileNotFoundError:
                continue
            if linked:
                raise ValueError("Linked evaluation manifest path")
        identity = {"schema_version": 1, "run_id": self.run_id, "task_id": task_id, "attempt": attempt}
        if path.exists():
            document = json.loads(path.read_text(encoding="utf-8"))
            if (not isinstance(document, dict)
                    or any(document.get(k) != v for k, v in identity.items())
                    or not isinstance(document.get("events"), list)):
                raise ValueError("Invalid evaluation manifest")
            document["provenance"] = "unverified"
            return path, document
        return path, {**identity, "provenance": "unverified", "events": []}

    def start(self, key, selection, base, *, resumed=False, route=None):
        path, document = self.read(*key)
        phase = "resume" if resumed else "start"
        exists = path.exists()
        if route is not None:
            if exists and document.get("route") != route:
                raise ValueError("Evaluation manifest does not match the classified worker route")
            if not exists:
                document["route"] = route
                save_json(path, document)
        if resumed or not exists:
            self.append(key, kind="attempt", source="controller", phase=phase, status="started",
                        selection_sha256=selection_metadata(selection), base=base)

    def append(self, key, **event):
        path, document = self.read(*key)
        document["events"].append({"id": len(document["events"]) + 1, "artifact_refs": [], **event})
        save_json(path, document)
        return document["events"][-1]["id"]

    def observe(self, key, phase, operation, directory, execute, *, argv=None,
                source="controller", links=None, stable=False, base=None, expected=None,
                stable_paths=(), expected_scope_hash=None):
        checked_scope = revision(directory, ignored_paths=stable_paths) if stable_paths else None
        checked = ({field: checked_scope[field] for field in _REVISION_FIELDS}
                   if checked_scope is not None else revision(directory))
        if expected is not None and checked != expected:
            raise ValueError("Checked revision differs from the commit candidate")
        if (expected_scope_hash is not None
                and (checked_scope is None
                     or checked_scope["ignored_scope_sha256"] != expected_scope_hash)):
            raise RevisionChanged("Ignored-file scope changed before the reusable check", {"code": None})
        kind = {"invoke": "worker", "literal_scope": "scope"}.get(operation, "check")
        event = {"kind": kind, "source": source,
                 "phase": phase, "operation": operation, "revision": checked, "base": base,
                 "location": "integration" if phase in ("integration", "final") else "worker",
                 "argv": ["[redacted]"] * len(argv) if argv is not None else None,
                 "attempts": links}
        if checked_scope is not None:
            event["ignored_scope_sha256"] = checked_scope["ignored_scope_sha256"]
        started = time.monotonic()
        check_id = self.append(key, **event, status="incomplete", code=None, seconds=None)
        try:
            result = execute()
            after_scope = (revision(directory, ignored_paths=stable_paths)
                           if stable and checked_scope is not None else None)
            after = ({field: after_scope[field] for field in _REVISION_FIELDS}
                     if after_scope is not None else revision(directory) if stable else None)
        except BaseException as error:
            status = "error" if isinstance(error, Exception) else "interrupted"
            if isinstance(error, WorkPaused):
                status = "paused"
            self.append(key, **event, check_id=check_id, status=status,
                        code=None, seconds=round(time.monotonic() - started, 3))
            raise
        code = result["code"] if argv is not None else (0 if source == "controller" else None)
        scope_changed = (checked_scope is not None and after_scope is not None
                         and checked_scope["ignored_scope_sha256"]
                         != after_scope["ignored_scope_sha256"])
        status = "changed" if stable and (checked != after or scope_changed) else "completed"
        self.append(key, **event, check_id=check_id, status=status, code=code,
                    seconds=round(time.monotonic() - started, 3),
                    timeout=bool(result["timeout"]) if argv is not None else None, revision_after=after,
                    ignored_scope_sha256_after=(after_scope["ignored_scope_sha256"]
                                                if after_scope is not None else None))
        if status == "changed":
            if scope_changed and checked == after:
                changed = "ignored files under declared task paths"
            else:
                changed = "staged content" if after["index_sha256"] != checked["index_sha256"] else "Git revision or files"
            raise RevisionChanged(f"Acceptance checks changed {changed}", result)
        return result
