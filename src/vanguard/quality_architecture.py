"""Change-aware module size and architecture decision checks."""

import fnmatch
from pathlib import Path

from .evaluation import git_bytes, is_link


SOURCE_SUFFIXES = {".py", ".rs", ".ts", ".tsx", ".js", ".jsx"}


def _names(data):
    return {entry.decode("utf-8", errors="surrogateescape") for entry in data.split(b"\0") if entry}


def check_architecture(directory, base, policy):
    root = Path(directory).resolve()
    changed = _names(git_bytes(root, "diff", "--no-renames", "--name-only", "-z", base, "--"))
    changed |= _names(git_bytes(root, "ls-files", "--others", "--exclude-standard", "-z"))
    ignored = policy.get("exclude", [])
    findings = []
    for name in sorted(changed):
        relative = Path(name)
        if (relative.suffix not in SOURCE_SUFFIXES or relative.is_absolute() or ".." in relative.parts
                or any(fnmatch.fnmatchcase(name, pattern) for pattern in ignored)):
            continue
        path = root / relative
        if not path.exists() and not path.is_symlink():
            continue
        if (not path.resolve().is_relative_to(root) or any(
                is_link(part.lstat()) for part in [path, *path.parents]
                if part != root and part.is_relative_to(root))):
            findings.append({"path": name, "severity": "error", "reason": "linked_source"})
            continue
        if not path.is_file():
            continue
        if path.stat().st_size > 8 * 1024 * 1024:
            findings.append({"path": name, "severity": "error", "reason": "source_too_large"})
            continue
        current = len(path.read_bytes().splitlines())
        if current <= policy["warn_lines"]:
            continue
        previous = 0
        exists = git_bytes(root, "--literal-pathspecs", "ls-tree", "-z", base, "--", name)
        if exists:
            previous = len(git_bytes(root, "cat-file", "blob", f"{base}:{name}").splitlines())
        if current > policy["max_lines"] and current > previous:
            severity = "error"
        elif current > policy["warn_lines"]:
            severity = "warning"
        else:
            continue
        findings.append({"path": name, "severity": severity, "reason": "module_size",
                         "lines": current, "baseline_lines": previous})
    architecture_paths = policy.get("architecture_paths", [])
    adr_paths = policy.get("adr_paths", [])
    touched = sorted(name for name in changed if any(fnmatch.fnmatchcase(name, p) for p in architecture_paths))
    decisions = sorted(name for name in changed if any(fnmatch.fnmatchcase(name, p) for p in adr_paths)
                       and (root / name).is_file() and (root / name).resolve().is_relative_to(root)
                       and (root / name).stat().st_size > 0)
    if touched and adr_paths and not decisions:
        findings.append({"severity": "error", "reason": "adr_required", "paths": touched})
    return {"ok": not any(f["severity"] == "error" for f in findings), "findings": findings,
            "changed_files": len(changed)}
