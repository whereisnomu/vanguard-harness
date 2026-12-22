"""Advisory, local review of changed lines. Findings never approve or reject a patch."""

import re
import subprocess
from pathlib import Path

from .gate import SENSITIVE_PATH

RULES = (
    ("dynamic-execution", "high", re.compile(r"\b(?:eval|exec)\s*\(")),
    ("shell-execution", "high", re.compile(r"\bshell\s*=\s*True\b")),
    ("unsafe-deserialization", "high", re.compile(r"\b(?:pickle|marshal)\.loads?\s*\(")),
    ("unsafe-yaml", "medium", re.compile(r"\byaml\.load\s*\(")),
    ("disabled-tls", "high", re.compile(r"\bverify\s*=\s*False\b")),
    ("debugger", "medium", re.compile(r"\b(?:breakpoint|pdb\.set_trace)\s*\(")),
    ("merge-marker", "high", re.compile(r"^(?:<{7}|={7}|>{7})(?:\s|$)")),
)
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
MAX_FILES = 300
MAX_FILE_BYTES = 1024 * 1024


def _git(repo, *args):
    result = subprocess.run(
        ["git", "--literal-pathspecs", "-C", str(repo), *args],
        capture_output=True, timeout=30, check=False,
    )
    if result.returncode:
        raise ValueError("Git could not inspect the requested revision or repository")
    return result.stdout


def _scan_line(path, number, line):
    return [{"path": path, "line": number, "rule": rule, "severity": severity}
            for rule, severity, pattern in RULES if pattern.search(line)]


def review_diff(repo, base="HEAD"):
    root = Path(repo).resolve()
    root = Path(_git(root, "rev-parse", "--show-toplevel").decode().strip()).resolve()
    oid = _git(root, "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}").decode().strip()
    tracked = _git(root, "diff", "--no-ext-diff", "--no-textconv", "--no-renames",
                   "--name-only", "-z", oid, "--").decode("utf-8", "surrogateescape").split("\0")
    untracked = _git(root, "ls-files", "--others", "--exclude-standard", "-z").decode(
        "utf-8", "surrogateescape").split("\0")
    paths = sorted(set(filter(None, tracked + untracked)))
    untracked = set(untracked)
    findings, skipped = [], []
    for path in paths[:MAX_FILES]:
        if SENSITIVE_PATH.search(path):
            findings.append({"path": path, "line": None, "rule": "sensitive-path", "severity": "medium"})
        file = root / path
        if file.is_symlink() or not file.resolve().is_relative_to(root):
            skipped.append(path)
            continue
        if file.exists() and (not file.is_file() or file.stat().st_size > MAX_FILE_BYTES):
            skipped.append(path)
            continue
        if path in untracked:
            if not file.is_file():
                skipped.append(path)
                continue
            raw = file.read_bytes()
            if b"\0" in raw:
                skipped.append(path)
                continue
            lines = raw.decode("utf-8", "replace").splitlines()
            for number, line in enumerate(lines, 1):
                findings.extend(_scan_line(path, number, line))
        else:
            patch = _git(root, "diff", "--no-ext-diff", "--no-textconv", "--no-renames",
                         "--unified=0", oid, "--", path).decode("utf-8", "replace")
            number = None
            for line in patch.splitlines():
                match = HUNK.match(line)
                if match:
                    number = int(match.group(1))
                elif number is not None and line.startswith("+"):
                    findings.extend(_scan_line(path, number, line[1:]))
                    number += 1
                elif number is not None and line.startswith(" "):
                    number += 1
    return {"schema_version": 1, "base": oid, "files_changed": len(paths),
            "files_scanned": min(len(paths), MAX_FILES) - len(skipped),
            "truncated": len(paths) > MAX_FILES, "skipped": skipped, "findings": findings,
            "note": "Pattern matches are advisory and may be false positives. Review the full diff."}
