"""Read-only project inspections and loopback service health checks."""

import ast
import hashlib
import ipaddress
import re
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

from .evaluation import git_bytes

_SKIP = {".git", ".vanguard", ".venv", "node_modules", "__pycache__", ".ssh", ".aws"}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def health_check(url, expected_status=200, expected_text=None, timeout=5):
    parsed = urllib.parse.urlsplit(url)
    host = parsed.hostname
    try:
        address = ipaddress.ip_address("127.0.0.1" if host == "localhost" else host)
        port = parsed.port
    except (ValueError, TypeError):
        raise ValueError("Health checks require a loopback address") from None
    if (not address.is_loopback or parsed.scheme not in ("http", "https") or parsed.username
            or parsed.password or parsed.query or parsed.fragment):
        raise ValueError("Use a loopback HTTP(S) URL without credentials, query or fragment")
    if type(expected_status) is not int or not 100 <= expected_status <= 599 or not 0 < timeout <= 60:
        raise ValueError("Invalid status or timeout")
    if expected_text is not None and (not isinstance(expected_text, str) or not 1 <= len(expected_text) <= 1024):
        raise ValueError("Expected text must contain 1..1024 characters")
    netloc = f"[{address}]" if address.version == 6 else str(address)
    if port is not None:
        netloc += f":{port}"
    target = urllib.parse.urlunsplit((parsed.scheme, netloc, parsed.path or "/", "", ""))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(target, timeout=timeout) as response:
            status = response.status
            body = response.read(65537) if expected_text is not None else b""
        matched = expected_text is None or expected_text.encode() in body[:65536]
        return {"ok": status == expected_status and matched, "status": status, "text_matched": matched}
    except urllib.error.HTTPError as error:
        return {"ok": error.code == expected_status and expected_text is None, "status": error.code,
                "text_matched": expected_text is None}
    except (OSError, urllib.error.URLError):
        return {"ok": False, "status": None, "text_matched": None}


def _files(repo, suffix):
    root = Path(repo).resolve()
    names = git_bytes(root, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
    result = []
    for raw in sorted(set(names.split(b"\0")) - {b""}):
        name = raw.decode("utf-8", errors="replace")
        relative = Path(name)
        if relative.suffix.lower() not in suffix or any(p in _SKIP or p.startswith(".env") for p in relative.parts):
            continue
        path = root / relative
        if (relative.is_absolute() or ".." in relative.parts or any(p.is_symlink() for p in [path, *path.parents])
                or not path.resolve().is_relative_to(root) or not path.is_file() or path.stat().st_size > 2_097_152):
            continue
        result.append((name, path))
    return result


def code_audit(repo):
    """Find Python candidates for review; dynamic references can invalidate them."""
    files = _files(repo, {".py"})
    references, definitions, bodies, skipped = set(), [], defaultdict(list), []
    for name, path in files:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=name)
        except (UnicodeError, SyntaxError, OSError):
            skipped.append(name)
            continue
        references.update(node.id for node in ast.walk(tree) if isinstance(node, ast.Name))
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            definitions.append({"path": name, "line": node.lineno, "name": node.name})
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                body = body[1:]
            serialized = ast.dump(ast.Module(body=body, type_ignores=[]), include_attributes=False)
            if sum(1 for _ in ast.walk(ast.Module(body=body, type_ignores=[]))) >= 20:
                bodies[hashlib.sha256(serialized.encode()).hexdigest()].append(definitions[-1])
    unused = [d for d in definitions if d["name"].startswith("_") and d["name"] not in references]
    duplicates = [group for group in bodies.values() if len(group) > 1]
    return {"files_scanned": len(files), "parse_skipped": skipped, "unused_private": unused,
            "duplicate_bodies": duplicates, "note": "Candidates only; dynamic references need manual review."}


def docs_check(repo):
    root = Path(repo).resolve()
    broken = []
    files = _files(root, {".md"})
    for name, path in files:
        fenced = False
        for number, line in enumerate(path.read_text(encoding="utf-8-sig", errors="replace").splitlines(), 1):
            if line.lstrip().startswith(("```", "~~~")):
                fenced = not fenced
            if fenced:
                continue
            for match in re.finditer(r"!?\[[^\]\n]*\]\((<[^>]+>|[^\s)]+)(?:\s+[^)]*)?\)", line):
                target = match[1].strip("<>")
                parsed = urllib.parse.urlsplit(target)
                if parsed.scheme or parsed.netloc or not parsed.path:
                    continue
                destination = (path.parent / urllib.parse.unquote(parsed.path)).resolve()
                if destination.is_relative_to(root) and not destination.exists():
                    broken.append({"path": name, "line": number, "target": target})
    return {"files_scanned": len(files), "broken_links": broken,
            "note": "Checks local inline link targets. Anchors and semantic accuracy require review."}
