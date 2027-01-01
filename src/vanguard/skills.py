"""Portable agent skills: catalog, validation and client installation.

A skill is a folder with a ``SKILL.md`` file. The file starts with a small
front matter block that gives the skill a name and a short description. Skills
are instructions for an agent; they do not grant permissions.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from pathlib import Path

SKILL_FILE = "SKILL.md"
MAX_SKILL_BYTES = 20000  # matches read_bounded() in agents.skill_context
NAME_RE = re.compile(r"[a-z0-9-]+")
CLIENT_PARTS = {
    "agents": (".agents", "skills"),
    "codex": (".codex", "skills"),
}


def _unquote(value):
    if len(value) >= 2 and value[0] == value[-1] == '"':
        try:
            return json.loads(value)
        except ValueError:
            return value[1:-1]
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")
    return value


def parse_front_matter(text):
    """Parse the small YAML subset used by SKILL.md front matter.

    Supports ``key: value`` pairs, quoted strings and the ``|`` / ``>`` block
    styles with optional ``-`` or ``+`` chomping. Nested mappings are skipped.
    Returns ``None`` when there is no closing ``---`` delimiter.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    end = next((index for index in range(1, len(lines)) if lines[index].strip() == "---"), None)
    if end is None:
        return None
    meta = {}
    index = 1
    while index < end:
        line = lines[index]
        if not line.strip() or line.lstrip().startswith("#") or line[:1].isspace():
            index += 1
            continue
        key, separator, value = line.partition(":")
        if not separator:
            index += 1
            continue
        key, value = key.strip(), value.strip()
        index += 1
        if value[:1] in ("|", ">"):
            folded = value.startswith(">")
            block = []
            while index < end and (not lines[index].strip() or lines[index][:1].isspace()):
                block.append(lines[index].strip())
                index += 1
            while block and not block[-1]:
                block.pop()
            value = " ".join(part for part in block if part) if folded else "\n".join(block)
        elif not value:
            while index < end and lines[index][:1].isspace():
                index += 1
            value = ""
        else:
            value = _unquote(value)
        meta[key] = value
    return meta


def validate_skill(directory):
    """Return ``(entry, errors, warnings)`` metadata for one skill folder."""
    directory = Path(directory)
    errors, warnings = [], []
    path = directory / SKILL_FILE
    meta = {}
    description = ""
    if not path.is_file():
        errors.append("SKILL.md is missing")
    else:
        raw = path.read_bytes()
        if len(raw) > MAX_SKILL_BYTES:
            errors.append(f"SKILL.md is larger than the {MAX_SKILL_BYTES}-byte worker limit")
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            errors.append("SKILL.md is not valid UTF-8")
            text = ""
        meta = parse_front_matter(text) if text else None
        if meta is None:
            errors.append("SKILL.md must start with a --- front matter block")
            meta = {}
        description = (meta.get("description") or "").strip()
        name = (meta.get("name") or "").strip()
        if not name:
            errors.append("front matter has no name")
        elif not NAME_RE.fullmatch(name):
            errors.append("front matter name must use lowercase letters, digits and hyphens")
        elif name != directory.name:
            errors.append(f"front matter name '{name}' does not match folder '{directory.name}'")
        if not description:
            errors.append("front matter has no description")
    entry = {
        "name": directory.name,
        "path": str(directory),
        "description": description[:300],
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
    }
    return entry, errors, warnings


def scan(directory):
    """Return validated entries for every skill folder directly under ``directory``."""
    directory = Path(directory)
    if not directory.is_dir():
        return []
    entries = []
    for child in sorted(directory.iterdir(), key=lambda path: path.name):
        if not child.is_dir() or child.name.startswith("."):
            continue
        if not (child / SKILL_FILE).is_file():
            continue
        entry, _, _ = validate_skill(child)
        entries.append(entry)
    bundled = Path(__file__).parent / "assets" / "skills"
    checkout = Path(__file__).resolve().parents[2] / ".agents" / "skills"
    if directory.resolve() == checkout and bundled.is_dir():
        for child in bundled.iterdir():
            if not (directory / child.name).exists() and (child / SKILL_FILE).is_file():
                entries.append(validate_skill(child)[0])
        entries.sort(key=lambda entry: entry["name"])
    return entries


def same_tree(left, right):
    left, right = Path(left), Path(right)
    left_files = {p.relative_to(left).as_posix(): p for p in left.rglob("*") if p.is_file()}
    right_files = {p.relative_to(right).as_posix(): p for p in right.rglob("*") if p.is_file()}
    return (left_files.keys() == right_files.keys()
            and all(left_files[name].read_bytes() == right_files[name].read_bytes() for name in left_files))


def client_dirs(home):
    """Default skill directories under one user home, keyed by client label."""
    home = Path(home)
    return {label: home.joinpath(*parts) for label, parts in CLIENT_PARTS.items()}


def installed_state(source, target):
    if not Path(target).exists():
        return "missing"
    return "same" if same_tree(source, target) else "different"


def catalog(directory, home=None):
    """Entries plus installation state for the shared and Codex skill folders."""
    entries = scan(directory)
    targets = client_dirs(home) if home is not None else {}
    for entry in entries:
        entry["installed"] = {
            label: installed_state(entry["path"], target / entry["name"])
            for label, target in targets.items()
        }
    return entries


def _copy_replace(source, target):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=f".{target.name}.", dir=target.parent))
    backup_dir = None
    try:
        shutil.copytree(source, temporary, dirs_exist_ok=True)
        if target.exists():
            backup_dir = Path(tempfile.mkdtemp(prefix=f".{target.name}.backup.", dir=target.parent))
            os.replace(target, backup_dir / "original")
        try:
            os.replace(temporary, target)
        except Exception:
            if backup_dir and (backup_dir / "original").exists():
                try:
                    os.replace(backup_dir / "original", target)
                except OSError as error:
                    raise OSError(f"Could not restore the previous skill; preserved at {backup_dir}") from error
            raise
    finally:
        shutil.rmtree(temporary, ignore_errors=True)
        if backup_dir and not (backup_dir / "original").exists():
            shutil.rmtree(backup_dir, ignore_errors=True)
    if backup_dir:
        shutil.rmtree(backup_dir, ignore_errors=True)


def install(source_dir, names=None, *, targets, replace=False):
    """Copy skills from ``source_dir`` into the given ``{label: directory}`` targets.

    Existing copies are compared byte-for-byte. A different copy is reported as
    ``conflict`` and preserved unless ``replace`` is true.
    """
    entries = {entry["name"]: entry for entry in scan(source_dir)}
    requested = list(names) if names else sorted(name for name, entry in entries.items() if entry["valid"])
    results = {}
    for name in requested:
        entry = entries.get(name)
        if entry is None:
            results[name] = {label: "missing" for label in targets}
            continue
        if not entry["valid"]:
            results[name] = {label: "invalid" for label in targets}
            continue
        source = Path(entry["path"])
        statuses = {}
        for label, directory in targets.items():
            target = Path(directory) / name
            if not target.exists():
                shutil.copytree(source, target, dirs_exist_ok=False)
                status = "installed"
            elif same_tree(source, target):
                status = "unchanged"
            elif replace:
                _copy_replace(source, target)
                status = "installed"
            else:
                status = "conflict"
            statuses[label] = status
        results[name] = statuses
    summary = {}
    for statuses in results.values():
        for status in statuses.values():
            summary[status] = summary.get(status, 0) + 1
    return {"requested": requested, "targets": {label: str(path) for label, path in targets.items()},
            "skills": results, "summary": dict(sorted(summary.items()))}


def validation_report(source_dir, names=None):
    entries = scan(source_dir)
    if names:
        by_name = {entry["name"]: entry for entry in entries}
        selected = []
        for name in names:
            selected.append(by_name.get(name) or {
                "name": name, "path": None, "description": "", "valid": False,
                "errors": ["skill folder was not found"], "warnings": [],
            })
    else:
        selected = entries
    errors = [{"name": entry["name"], "errors": entry["errors"]}
              for entry in selected if entry["errors"]]
    warnings = [{"name": entry["name"], "warnings": entry["warnings"]}
                for entry in selected if entry["warnings"]]
    return {"source": str(Path(source_dir)), "valid": not errors, "checked": len(selected),
            "skills": [entry["name"] for entry in selected], "errors": errors, "warnings": warnings}
