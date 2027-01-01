"""Offline dependency license inventory and explicit SPDX allow-list policy."""

import json
import re
import tomllib
from pathlib import Path

from .contracts import safe_relative


def license_allowed(expression, allowed):
    """Evaluate SPDX AND/OR expressions. Unknown identifiers and malformed input fail closed."""
    if not isinstance(expression, str) or not expression.strip() or len(expression) > 4096:
        return False
    tokens = re.findall(r"\(|\)|[A-Za-z0-9][A-Za-z0-9.+:-]*|\S", expression)
    position = 0
    permitted = {entry.casefold() for entry in allowed}

    def atom():
        nonlocal position
        if position >= len(tokens):
            raise ValueError()
        token = tokens[position]
        position += 1
        if token == "(":
            result = disjunction()
            if position >= len(tokens) or tokens[position] != ")":
                raise ValueError()
            position += 1
            return result
        if token.upper() in ("AND", "OR", "WITH") or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+:-]*", token):
            raise ValueError()
        if position < len(tokens) and tokens[position].upper() == "WITH":
            position += 1
            if (position >= len(tokens) or tokens[position].upper() in ("AND", "OR", "WITH")
                    or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+:-]*", tokens[position])):
                raise ValueError()
            token += " WITH " + tokens[position]
            position += 1
        return token.casefold() in permitted

    def conjunction():
        nonlocal position
        result = atom()
        while position < len(tokens) and tokens[position].upper() == "AND":
            position += 1
            right = atom()
            result = result and right
        return result

    def disjunction():
        nonlocal position
        result = conjunction()
        while position < len(tokens) and tokens[position].upper() == "OR":
            position += 1
            right = conjunction()
            result = result or right
        return result

    try:
        result = disjunction()
        return result and position == len(tokens)
    except (ValueError, RecursionError):
        return False


def _read(root, name):
    safe_relative(name)
    path = (root / name).resolve()
    if not path.is_relative_to(root) or not path.is_file() or path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError(f"Missing, unsafe or oversized license input: {name}")
    return path.read_text(encoding="utf-8-sig")


def check_licenses(directory, policy):
    """Inspect locked third-party packages; absent license evidence is a violation."""
    root = Path(directory).resolve()
    overrides = {}
    if policy.get("inventory"):
        document = json.loads(_read(root, policy["inventory"]))
        if not isinstance(document, dict):
            raise ValueError("Invalid license inventory")
        overrides = document.get("packages", {})
        if not isinstance(overrides, dict) or any(not isinstance(v, str) for v in overrides.values()):
            raise ValueError("Invalid license inventory")
    packages = {}

    def record(identity, license_value):
        if identity in packages and packages[identity] != license_value:
            raise ValueError(f"Conflicting license evidence for {identity}")
        packages[identity] = license_value

    for lock in policy["locks"]:
        data = _read(root, lock)
        name = Path(lock).name
        if name == "package-lock.json":
            document = json.loads(data)
            entries = document.get("packages") if isinstance(document, dict) else None
            if not isinstance(entries, dict) or "" not in entries:
                raise ValueError("npm lockfile version 2 or 3 is required")
            for path, entry in entries.items():
                if not isinstance(entry, dict):
                    raise ValueError("Invalid npm lockfile package")
                if "node_modules/" not in path or entry.get("link"):
                    continue
                package = entry.get("name") or path.rsplit("node_modules/", 1)[-1]
                if not entry.get("version"):
                    raise ValueError("npm package version missing")
                record(f"npm:{package}@{entry['version']}", entry.get("license"))
        elif name == "Cargo.lock":
            entries = tomllib.loads(data).get("package")
            if not isinstance(entries, list) or not entries:
                raise ValueError("Invalid Cargo lockfile")
            for entry in entries:
                if not isinstance(entry, dict) or not entry.get("name") or not entry.get("version"):
                    raise ValueError("Invalid Cargo lockfile package")
                if entry.get("source"):
                    record(f"cargo:{entry['name']}@{entry['version']}", None)
        elif name == "uv.lock":
            entries = tomllib.loads(data).get("package")
            if not isinstance(entries, list) or not entries:
                raise ValueError("Invalid uv lockfile")
            for entry in entries:
                if (not isinstance(entry, dict) or not entry.get("name") or not entry.get("version")
                        or not isinstance(entry.get("source", {}), dict)):
                    raise ValueError("Invalid uv lockfile package")
                source = entry.get("source", {})
                if "registry" in source or "git" in source or "url" in source:
                    record(f"python:{entry['name']}@{entry['version']}", None)
        else:
            raise ValueError(f"Unsupported license lockfile: {name}")
    violations = []
    for identity, declared in sorted(packages.items()):
        # An inventory can supply missing evidence, but cannot override a lockfile's license.
        expression = declared or overrides.get(identity)
        if not license_allowed(expression, policy["allow"]):
            violations.append({"package": identity, "license": expression or "unknown"})
    return {"ok": not violations, "package_count": len(packages), "violations": violations}
