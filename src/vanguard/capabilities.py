"""Bounded planning metadata for the installed worker capabilities."""

import json
import os
import re
import stat
from itertools import islice
from pathlib import Path

from .agents import tools_for
from .contracts import ContractError
from .evaluation import is_link


MAX_FRONTMATTER_BYTES = 8192
MAX_SKILLS = 128
MAX_ROOT_ENTRIES = 256
SKILL_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")


def _frontmatter(path):
    remaining = MAX_FRONTMATTER_BYTES
    with path.open("rb") as stream:
        opening = stream.readline(remaining + 1)
        remaining -= len(opening)
        if remaining < 0 or opening.removeprefix(b"\xef\xbb\xbf").rstrip(b"\r\n") != b"---":
            raise ValueError("expected opening frontmatter delimiter")
        while remaining:
            line = stream.readline(remaining + 1)
            remaining -= len(line)
            if not line or remaining < 0:
                break
            if line.rstrip(b"\r\n") == b"---":
                return
            yield line.decode("utf-8").rstrip("\r\n")
    raise ValueError("missing closing delimiter within the frontmatter limit")


def _scalar(value):
    if value.startswith('"'):
        return json.loads(value)
    if value.startswith("'"):
        if not re.fullmatch(r"'(?:[^']|'')*'", value):
            raise ValueError("invalid single-quoted text")
        return value[1:-1].replace("''", "'")
    value = value.split(" #", 1)[0].rstrip()
    if (not value or value[0] in "[{#&*!>|@\x60"
            or value.startswith(("- ", "? ", ": ")) or ": " in value or value.endswith(":")
            or value.casefold() in {"true", "false", "null", "~", ".nan", ".inf", "-.inf", "+.inf"}
            or re.fullmatch(r"[+-]?(?:[0-9][0-9_.]*|\.[0-9]+)(?:e[+-]?[0-9]+)?", value, re.I)):
        raise ValueError("expected plain or quoted text")
    return value


def _skill_metadata(path):
    fields = {}
    current = None
    try:
        for line in _frontmatter(path):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if line.startswith(" ") and current:
                fields[current].append(line.strip())
                continue
            current = None
            key, _, value = line.partition(":")
            if key in ("name", "description"):
                if key in fields:
                    raise ValueError(f"duplicate {key}")
                current = key
                fields[key] = [value.strip()]
        name, *name_continuation = fields.get("name", [""])
        description, *description_lines = fields.get("description", [""])
        name = _scalar(name)
        if description in (">", ">-", ">+", "|", "|-", "|+"):
            description = " ".join(description_lines)
        elif not description_lines:
            description = _scalar(description)
        else:
            raise ValueError("multiline description requires a block scalar")
        if name_continuation or not SKILL_NAME.fullmatch(name):
            raise ValueError("invalid skill name")
        if (not description.strip() or len(description) > 1024
                or any(not char.isprintable() for char in description)):
            raise ValueError("description must contain 1..1024 printable characters")
        return {"name": name, "description": description}
    except (OSError, ValueError) as error:
        raise ContractError(f"Invalid skill metadata in {path}: {error}") from error


def _unlinked_mode(path):
    info = path.lstat()
    if is_link(info):
        raise ContractError(f"Linked skill catalog path: {path}")
    return info.st_mode


def _installed_skills(root):
    if ".." in root.parts:
        raise ContractError("Worker skill root must not contain traversal")
    root = root.absolute()
    skills = {}
    try:
        for directory in (*reversed(root.parents), root):
            if not stat.S_ISDIR(_unlinked_mode(directory)):
                raise ContractError(f"Expected a worker skill directory: {directory}")
        with os.scandir(root) as children:
            entries = [Path(child.path) for child in islice(children, MAX_ROOT_ENTRIES + 1)]
        if len(entries) > MAX_ROOT_ENTRIES:
            raise ContractError(f"Worker skill root exceeds {MAX_ROOT_ENTRIES} entries")
        for directory in sorted(entries):
            if not stat.S_ISDIR(_unlinked_mode(directory)):
                continue
            path = directory / "SKILL.md"
            try:
                mode = _unlinked_mode(path)
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(mode):
                raise ContractError(f"Expected a regular skill file: {path}")
            if len(skills) == MAX_SKILLS:
                raise ContractError(f"Worker skill catalog exceeds {MAX_SKILLS} skills")
            skill = _skill_metadata(path)
            name = skill["name"]
            if name in skills:
                raise ContractError(f"Duplicate skill name {name}: {path}")
            if name != directory.name:
                raise ContractError(f"Skill name {name} must match its directory: {directory}")
            skills[name] = skill
    except OSError as error:
        raise ContractError(f"Cannot read worker skill root {root}: {error}") from error
    return [skills[name] for name in sorted(skills)]


def _worker_tools(skills):
    # Keep the existing gates discoverable even when their skills are unavailable.
    skill_names = {skill["name"] for skill in skills} | {"cli-anything", "modern-web-guidance"}
    tools = {}
    for schema in tools_for({}):
        function = schema["function"]
        tools[function["name"]] = _tool_metadata(function, [])
    for name in sorted(skill_names):
        for schema in tools_for({"skills": [name]}):
            function = schema["function"]
            if function["name"] not in tools:
                tools[function["name"]] = _tool_metadata(function, [name])
    return [tools[name] for name in sorted(tools)]


def _tool_metadata(function, required_skills):
    return {
        "name": function["name"],
        "description": function["description"],
        "backends": ["local"],
        "required_skills": required_skills,
    }


def build_catalog(skills_root):
    """Return JSON-ready metadata from the skill root used for worker execution."""
    skills = _installed_skills(Path(skills_root))
    return {"skills": skills, "tools": _worker_tools(skills)}
