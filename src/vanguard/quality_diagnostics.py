"""Parse supported tool diagnostics without treating tool failures as legacy debt."""

import json
import re
from collections import Counter


def _path(value, root=None):
    value = str(value).replace("\\", "/")
    if root:
        prefix = str(root).replace("\\", "/").rstrip("/") + "/"
        if value.casefold().startswith(prefix.casefold()):
            value = value[len(prefix):]
    return value.removeprefix("./")


def _item(path, code, message, line=None, column=None, root=None):
    return {"path": _path(path, root), "code": str(code), "message": str(message).strip(),
            "line": line, "column": column}


def parse_diagnostics(format_name, output, exit_code, root=None, timeout=False):
    """Return complete=False when output cannot safely support baseline comparison."""
    items = []
    codes = {"ruff": (0, 1), "cargo": (0, 101), "typescript": (0, 1, 2)}
    complete = not timeout and exit_code in codes.get(format_name, ())
    if not complete:
        return {"complete": False, "items": [], "exit_code": exit_code}
    try:
        if format_name == "ruff":
            rows = json.loads(output.lstrip("\ufeff"))
            if not isinstance(rows, list):
                raise ValueError()
            for row in rows:
                loc = row["location"]
                if not row.get("code"):
                    raise ValueError()
                items.append(_item(row["filename"], row["code"],
                                   row["message"], loc.get("row"), loc.get("column"), root))
        elif format_name == "cargo":
            finished = False
            for line in output.splitlines():
                if not line.strip():
                    continue
                if not line.lstrip().startswith("{"):
                    # Cargo prints progress on stderr, merged with stdout by the runner.
                    if re.match(r"^\s*(Checking|Compiling|Finished|Downloading|Downloaded|Updating|Locking)\b", line):
                        continue
                    if re.match(r"^\s*(warning: .*generated .*warning|error: could not compile|"
                                r"warning: build failed)", line):
                        continue
                    raise ValueError()
                row = json.loads(line)
                if row.get("reason") == "build-finished":
                    if finished or row.get("success") is not (exit_code == 0):
                        raise ValueError()
                    finished = True
                if row.get("reason") != "compiler-message":
                    continue
                msg = row["message"]
                if msg.get("level") not in ("error", "warning"):
                    continue
                code = (msg.get("code") or {}).get("code")
                # Rust compiler errors cannot be grandfathered as lint debt.
                if not code or re.fullmatch(r"E\d{4}", code):
                    raise ValueError()
                primary = next((s for s in msg.get("spans", []) if s.get("is_primary")), None)
                if not primary:
                    raise ValueError()
                items.append(_item(primary["file_name"], code, msg["message"],
                                   primary.get("line_start"), primary.get("column_start"), root))
            if not finished:
                raise ValueError()
        elif format_name == "typescript":
            pattern = re.compile(r"^(.+?)\((\d+),(\d+)\): (error|warning) (TS\d+): (.*)$")
            for line in output.splitlines():
                match = pattern.match(line)
                if match:
                    path, row, col, _, code, message = match.groups()
                    items.append(_item(path, code, message, int(row), int(col), root))
                elif line.strip():
                    if line[:1].isspace() and items and not re.search(r"\b(?:error|warning) TS\d+:", line):
                        items[-1]["message"] += "\n" + line.strip()
                    else:
                        raise ValueError()
        else:
            raise ValueError()
    except (ValueError, KeyError, TypeError, AttributeError):
        complete = False
    if exit_code != 0 and not items:
        complete = False
    return {"complete": complete, "items": items, "exit_code": exit_code}


def compare_diagnostics(baseline, candidate):
    """Compare multisets of diagnostics, ignoring line movement within a file."""
    def key(item):
        return item["path"], item["code"], item["message"]

    before = Counter(key(item) for item in baseline["items"])
    after = Counter(key(item) for item in candidate["items"])
    added, resolved = after - before, before - after
    remaining = added.copy()
    new_items = []
    for item in candidate["items"]:
        identity = key(item)
        if remaining[identity]:
            new_items.append(item)
            remaining[identity] -= 1
    complete = baseline["complete"] and candidate["complete"]
    return {"ok": bool(complete and not added), "complete": bool(complete),
            "new_count": sum(added.values()), "existing_count": sum((before & after).values()),
            "resolved_count": sum(resolved.values()), "new": new_items[:200]}
