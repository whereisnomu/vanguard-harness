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


def revision(directory):
    """Fingerprint index entries and raw tracked/non-ignored untracked files."""
    directory = Path(directory)
    head = git_bytes(directory, "rev-parse", "HEAD").decode("ascii").strip()
    index = git_bytes(directory, "ls-files", "--stage", "-z")
    names = git_bytes(directory, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
    # Submodule entries (mode 160000) are gitlinks: the path is a directory of
    # another repository, not a file we can fingerprint here.
    gitlinks = set()
    for record in index.split(b"\0"):
        if record.startswith(b"160000 "):
            gitlinks.add(record.split(b"\t", 1)[1].decode("utf-8"))
    files = []
    for raw in sorted(set(names.split(b"\0")) - {b""}):
        name = raw.decode("utf-8")
        if name in gitlinks:
            files.append((name, "gitlink", None))
            continue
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
            files.append((name, "missing", None))
            continue
        if is_link(info):
            if not stat.S_ISLNK(info.st_mode):
                raise ValueError("Evaluation snapshot crosses a reparse point")
            entry = ("symlink", hashlib.sha256(os.fsencode(os.readlink(path))).hexdigest())
        elif stat.S_ISREG(info.st_mode):
            with path.open("rb") as stream:
                entry = (info.st_mode & 0o777, hashlib.file_digest(stream, "sha256").hexdigest())
        else:
            raise ValueError("Unsupported tracked file type in evaluation snapshot")
        files.append((name, *entry))
    return {"head": head, "index_sha256": hashlib.sha256(index).hexdigest(),
            "files_sha256": hashlib.sha256(json.dumps(files).encode()).hexdigest()}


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
                source="controller", links=None, stable=False, base=None, expected=None):
        checked = revision(directory)
        if expected is not None and checked != expected:
            raise ValueError("Checked revision differs from the commit candidate")
        kind = {"invoke": "worker", "literal_scope": "scope"}.get(operation, "check")
        event = {"kind": kind, "source": source,
                 "phase": phase, "operation": operation, "revision": checked, "base": base,
                 "location": "integration" if phase in ("integration", "final") else "worker",
                 "argv": ["[redacted]"] * len(argv) if argv is not None else None,
                 "attempts": links}
        started = time.monotonic()
        check_id = self.append(key, **event, status="incomplete", code=None, seconds=None)
        try:
            result = execute()
            after = revision(directory) if stable else None
        except BaseException as error:
            status = "error" if isinstance(error, Exception) else "interrupted"
            if isinstance(error, WorkPaused):
                status = "paused"
            self.append(key, **event, check_id=check_id, status=status,
                        code=None, seconds=round(time.monotonic() - started, 3))
            raise
        code = result["code"] if argv is not None else (0 if source == "controller" else None)
        status = "changed" if stable and checked != after else "completed"
        self.append(key, **event, check_id=check_id, status=status, code=code,
                    seconds=round(time.monotonic() - started, 3),
                    timeout=bool(result["timeout"]) if argv is not None else None, revision_after=after)
        if status == "changed":
            changed = "staged content" if after["index_sha256"] != checked["index_sha256"] else "Git revision or files"
            raise RevisionChanged(f"Acceptance checks changed {changed}", result)
        return result
