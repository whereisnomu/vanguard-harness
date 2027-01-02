"""Bounded local export of Markdown documents into addressable XML catalogs."""

import hashlib
import json
import os
import re
import stat
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree as ET

from .code_search import Skipped, directory_handle, entry_stat, file_handle, fingerprint, validate_directory
from .knowledge import knowledge_xml, split_sections
from .storage import write_bytes
from .xml_context import _serialize
from .xml_safety import parse_xml

MAX_DOCUMENT_BYTES = 512 * 1024
MAX_TOTAL_BYTES = 32 * 1024 * 1024
MAX_DOCUMENTS = 2000
MAX_ENTRIES = 20000
MAX_DEPTH = 32


def read_document(path, limit=MAX_DOCUMENT_BYTES):
    with Path(path).open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"Document exceeds {limit} bytes: {path}")
    return data


def find_documents(catalog_data, query, limit=10):
    """Find catalog entries by path or ID without returning document contents."""
    if not isinstance(query, str) or not query.strip() or len(query) > 200:
        raise ValueError("Provide a search query of 1..200 characters")
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("Knowledge search limit must be 1..50")
    root = parse_xml(catalog_data, max_bytes=4 * 1024 * 1024, max_nodes=MAX_DOCUMENTS + 1)
    if root.tag != "knowledge_catalog" or root.attrib != {"version": "1"}:
        raise ValueError("Unsupported knowledge catalog")
    fields = {"id", "source", "href", "sha256", "xml_sha256"}
    seen, matches = set(), []
    terms = query.casefold().split()
    for node in root:
        if node.tag != "document" or set(node.attrib) != fields or len(node) or (node.text or "").strip():
            raise ValueError("Invalid knowledge catalog entry")
        entry = dict(node.attrib)
        source, key = entry["source"], entry["id"]
        path = PurePosixPath(source)
        if (not source or not path.parts or path.is_absolute() or path.as_posix() != source or ".." in path.parts
                or "\\" in source or ":" in source or any(ord(char) < 32 for char in source)
                or key != "doc-" + hashlib.sha256(source.encode("utf-8")).hexdigest()[:24]
                or entry["href"] != f"documents/{key}.xml" or key in seen
                or any(not re.fullmatch(r"[0-9a-f]{64}", entry[field]) for field in ("sha256", "xml_sha256"))):
            raise ValueError("Invalid knowledge catalog entry")
        seen.add(key)
        haystack = (source + " " + key).casefold()
        if all(term in haystack for term in terms):
            matches.append(entry)
    matches.sort(key=lambda entry: (entry["source"].casefold(), entry["source"]))
    return {"matches": matches[:limit], "total": len(matches), "truncated": len(matches) > limit}


def _sources(source, *, issues=None):
    """Read bounded, pinned project files for both knowledge views."""
    trace = issues is not None
    if trace:
        from .analyzer import _private

    extensions = (".md", ".py") if trace else (".md",)
    source = Path(source).absolute()
    if source.is_symlink() or source.is_junction() or not source.is_dir():
        raise ValueError("Source must be a regular directory")
    documents, entries, total = [], 0, 0
    ancestry = []

    def check_ancestry():
        for path, parent, fd, identity in ancestry:
            validate_directory(path, parent, fd, identity)

    def visit(directory, fd, depth):
        nonlocal entries, total
        if depth > MAX_DEPTH:
            raise ValueError("Knowledge source exceeds depth limit")
        check_ancestry()
        names = []
        with os.scandir(directory if os.name == "nt" else fd) as children:
            for child in children:
                entries += 1
                if entries > MAX_ENTRIES:
                    raise ValueError("Knowledge source exceeds entry limit")
                if not child.name.startswith(".") and not (trace and _private(child.name)):
                    names.append(child.name)
        for name in sorted(names):
            check_ancestry()
            path = directory / name
            info = path.lstat() if os.name == "nt" else os.stat(name, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                continue
            if stat.S_ISDIR(info.st_mode) and name not in ("node_modules", "vendor", "__pycache__", "target"):
                with directory_handle(path, fd, expected=info, pin=True, retain=True) as (child_fd, identity):
                    ancestry.append((path, fd, child_fd, identity))
                    try:
                        visit(path, child_fd, depth + 1)
                    finally:
                        ancestry.pop()
            elif stat.S_ISREG(info.st_mode) and path.suffix.lower() in extensions:
                relative = path.relative_to(source).as_posix()
                if trace and (info.st_nlink != 1 or info.st_size > MAX_DOCUMENT_BYTES):
                    reason = "hardlink" if info.st_nlink != 1 else "oversize"
                    issues.append(dict(source=relative, reason=reason))
                    continue
                if info.st_nlink != 1:
                    raise ValueError("Hardlinked knowledge documents are not accepted")
                if len(documents) >= MAX_DOCUMENTS or info.st_size > MAX_DOCUMENT_BYTES:
                    raise ValueError("Knowledge source exceeds document limits")
                if total + info.st_size > MAX_TOTAL_BYTES:
                    raise ValueError("Knowledge source exceeds byte limit")
                try:
                    with file_handle(path, fd, info) as file_fd:
                        check_ancestry()
                        data = bytearray()
                        while len(data) <= info.st_size:
                            block = os.read(file_fd, min(65536, info.st_size + 1 - len(data)))
                            if not block:
                                break
                            data.extend(block)
                        check_ancestry()
                        if len(data) != info.st_size or fingerprint(entry_stat(path, fd)) != fingerprint(info):
                            raise ValueError("Knowledge document changed during export")
                except (Skipped, OSError):
                    if not trace:
                        raise
                    issues.append(dict(source=relative, reason="unreadable"))
                    continue
                total += len(data)
                documents.append((path.relative_to(source).as_posix(), bytes(data)))

    try:
        with directory_handle(source, pin=True, retain=True) as (fd, identity):
            ancestry.append((source, None, fd, identity))
            visit(source, fd, 0)
            check_ancestry()
    except (Skipped, OSError) as exc:
        raise ValueError("Knowledge source changed or could not be read") from exc
    return sorted(documents)


def trace_catalog(source, query=None, *, revision=None):
    """Return a live JSON-compatible view of project relationships."""
    return _snapshot(source, query, revision)[0]


def _snapshot(source, query, revision):
    from .agentnet_traceability import build_trace

    issues = []
    documents = _sources(source, issues=issues)
    return build_trace(Path(source).resolve(), documents, query, revision, issues), documents


def _context_priority(node):
    status = node.get("evidence", {}).get("status", "absent")
    return (len(node["path"]), node["kind"] != "requirement",
            sum(edge["basis"] == "inferred" for edge in node["path"]),
            {"passed": 0, "failed": 0, "absent": 1, "stale": 2}[status],
            node["kind"] != "test", node["id"])


def context_catalog(source, query, *, budget, revision=None, limit=100, evidence=()):
    """Pack live catalog data. Only the returned context string consumes the budget."""
    from .agentnet_impact import impact

    if type(budget) is not int or budget < 0:
        raise ValueError("Expected a non-negative byte budget")
    trace, documents = _snapshot(source, None, revision)
    report = impact(trace, query, limit, evidence)
    return _pack_context(source, documents, report, budget)


def _pack_context(source, documents, report, budget, *, include_rules=True):
    affected = report.pop("affected")
    files = dict(documents)
    selected, omitted = [], []
    report.update(budget=budget, used=0, context="", selected=selected, omitted=omitted)
    payload = {}
    # Reserve the existing worker's root file verbatim. This view grants no permissions.
    if include_rules:
        rules = Path(source) / "AGENTS.md"
        try:
            rules.lstat()
        except FileNotFoundError:
            if "AGENTS.md" in files:
                return dict(report, status="rules_unavailable")
        except OSError:
            return dict(report, status="rules_unavailable")
        else:
            try:
                payload["AGENTS.md"] = files["AGENTS.md"].decode("utf-8")
            except (KeyError, UnicodeDecodeError):
                return dict(report, status="rules_unavailable")
    payload["data"] = []

    def serialize(value):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

    base = serialize(payload)
    used = len(base.encode())
    report["minimum"] = used
    if used > budget:
        return dict(report, status="insufficient_budget")
    lines = {}
    sections = {}
    included = {}
    for node in sorted(affected, key=_context_priority):
        path = node["source"]
        if path == "AGENTS.md":
            omitted.append(dict(id=node["id"], reason="already_included"))
            continue
        if path not in lines and path not in sections:
            text = files[path].decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
            if node["kind"] == "requirement":
                sections[path] = {s["id"]: s["text"] for s in split_sections(text)}
            else:
                lines[path] = text.split("\n")
        excerpt = sections[path][node["id"]] if path in sections else lines[path][node["line"] - 1]
        location = path, node["line"]
        entry = (dict(node, text_from=included[location]) if location in included
                 else dict(node, text=excerpt))
        cost = len(serialize(entry).encode()) + bool(selected)
        if used + cost > budget:
            omitted.append(dict(id=node["id"], reason="budget"))
            continue
        used += cost
        included.setdefault(location, node["id"])
        payload["data"].append(entry)
        selected.append(dict(id=node["id"], distance=len(node["path"]),
                             reason="linked" if node["path"] else "query",
                             evidence=node.get("evidence", {}).get("status")))
    return dict(report, context=serialize(payload), used=used)


def worker_context(source, task, *, budget=4096):
    """Select supplemental data within the assigned paths. Rules are supplied by the worker."""
    from .agentnet_impact import impact
    from .contracts import owns

    if type(budget) is not int or budget < 0:
        raise ValueError("Expected a non-negative byte budget")
    paths = task.get("paths", [])
    # A single literal file already has a direct read path in the worker.
    if not paths or (len(paths) == 1 and not paths[0].endswith("/")):
        return None
    trace, documents = _snapshot(source, None, None)
    words = set(re.findall(r"\w{4,}", (task.get("title", "") + " " + task.get("prompt", "")).casefold()))
    candidates = []
    for path in trace["sources"]:
        if path == "AGENTS.md" or not owns(path, paths):
            continue
        exact = any(path == p.rstrip("/") for p in paths)
        relevance = sum(word in path.casefold() for word in words)
        if exact or relevance:
            candidates.append((not exact, -relevance, path))
    affected = {}
    for _, _, path in sorted(candidates)[:3]:
        for node in impact(trace, path, 100, ())["affected"]:
            if (node["source"] == "AGENTS.md" or not owns(node["source"], paths)
                    or any(not owns(edge["source"], paths) for edge in node["path"])):
                continue
            previous = affected.get(node["id"])
            if previous is None or len(node["path"]) < len(previous["path"]):
                affected[node["id"]] = node
    if not affected:
        return None
    report = {"affected": list(affected.values()), "status": trace["status"]}
    packed = _pack_context(source, documents, report, budget, include_rules=False)
    if not packed["selected"]:
        return None
    return packed["context"]


def observe_pytest(source, test, approved_check):
    """Bracket a controller-approved single-test check with live snapshots."""
    from .agentnet_impact import observation

    root = Path(source).resolve()
    before = trace_catalog(root)
    result = approved_check(root)
    return observation(before, trace_catalog(root), test, result, root)


def compare_pytest(baseline, candidate):
    """Compare trusted observations across revisions for an unchanged test file."""
    from .agentnet_impact import compare_observations

    return compare_observations(baseline, candidate)


def impact_catalog(source, query, *, revision=None, limit=100, evidence=()):
    """Explain potential impact using a new trace of the current sources."""
    from .agentnet_impact import impact

    return impact(trace_catalog(source, revision=revision), query, limit, evidence)


def catalog_files(source):
    """Create deterministic artifacts in memory without following linked entries."""
    documents = _sources(source)
    result = {}
    catalog = ET.Element("knowledge_catalog", {"version": "1"})
    for relative, data in sorted(documents):
        key = "doc-" + hashlib.sha256(relative.encode("utf-8")).hexdigest()[:24]
        href = f"documents/{key}.xml"
        if href in result:
            raise ValueError("Knowledge document ID collision")
        xml = knowledge_xml(data.decode("utf-8"), key).encode("utf-8")
        result[href] = xml
        ET.SubElement(catalog, "document", {"id": key, "source": relative, "href": href,
                      "sha256": hashlib.sha256(data).hexdigest(),
                      "xml_sha256": hashlib.sha256(xml).hexdigest()})
    result["catalog.xml"] = _serialize(catalog).encode("utf-8")
    return result


def build_catalog(source, output, *, check=False):
    source_path = Path(source)
    source, output = source_path.resolve(), Path(output).resolve()
    inside = output.relative_to(source).parts if output.is_relative_to(source) else ()
    # The scanner always excludes .vanguard, so a cache below it cannot recurse.
    if output == source or (inside and not (len(inside) > 1 and inside[0] == ".vanguard")):
        raise ValueError("Choose an output directory outside the source tree")
    artifacts = catalog_files(source_path)
    if check:
        if not output.is_dir():
            raise ValueError("Knowledge catalog directory is missing")
        actual = {p.relative_to(output).as_posix() for p in output.rglob("*") if p.is_file()}
        if actual != set(artifacts) or any(read_document(output / name, 4 * 1024 * 1024) != data
                                            for name, data in artifacts.items()):
            raise ValueError("Knowledge catalog is stale or modified")
    else:
        if output.exists() and (not output.is_dir() or any(output.iterdir())):
            raise ValueError("Knowledge output must be a new or empty directory")
        for name, data in artifacts.items():
            write_bytes(output / name, data)
    return {"documents": len(artifacts) - 1, "output": str(output), "status": "valid" if check else "built"}
