"""Bounded planning metadata for the installed worker capabilities."""

import json
import os
import re
import stat
from itertools import islice
from pathlib import Path

from .agents import SPECIALIZED_TOOLS, TOOLS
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


def _worker_tools():
    tools = [_tool_metadata(schema["function"], []) for schema in TOOLS]
    tools.extend(_tool_metadata(schema["function"], [skill]) for skill, schema in SPECIALIZED_TOOLS.items())
    return sorted(tools, key=lambda tool: tool["name"])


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
    return {"skills": skills, "tools": _worker_tools()}


"""Safe, read-only capability report for an already selected worker route."""


CAPABILITIES = ("files", "terminal", "local_browser", "vision", "native_ui", "app_config")
WORKER_BACKENDS = {"hermes", "codex", "local"}


def capability_report(profile, *, local_browser=False):
    """Describe known route capabilities without probing credentials or providers.

    ``local_browser`` must come from the effective task route, not the profile's
    model name. Installation, authentication, and live readiness are deliberately
    unknown because this report performs no executable, auth, or network probes.
    """
    backend = profile.get("backend") if isinstance(profile, dict) else None
    known_backend = backend in WORKER_BACKENDS
    capabilities = {}
    for name in CAPABILITIES:
        status = "unknown"
        evidence = "none"
        reason = "No evidence for this capability on the selected route."
        if known_backend and name in ("files", "terminal"):
            status, evidence = "available", "worker-route"
            reason = "The selected worker route exposes this tool."
        elif name == "local_browser" and known_backend:
            status = "available" if local_browser else "unavailable"
            evidence = "effective-route"
            reason = ("Browser integration is enabled on the effective route." if local_browser
                      else "The effective route does not include browser integration.")
        capabilities[name] = {"status": status, "provider": backend if known_backend else None,
                              "evidence": evidence, "reason": reason}

    unknown = {"status": "unknown", "evidence": "not-probed",
               "reason": "No installation, authentication, or live readiness probe was run."}
    return {"version": 1, "capabilities": capabilities,
            "installation": dict(unknown), "authentication": dict(unknown),
            "live_readiness": dict(unknown)}
