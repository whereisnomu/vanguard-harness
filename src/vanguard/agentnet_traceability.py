"""Static relationships in the project knowledge catalog."""

import ast
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import PurePosixPath

from .knowledge import split_sections

VERSION = 1
DEFINITIONS = (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)


def _module(path):
    parts = list(path.with_suffix("").parts)
    if parts[0] == "src":
        parts.pop(0)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _references(body):
    pending = list(body)
    while pending:
        node = pending.pop()
        if isinstance(node, DEFINITIONS):
            continue
        if isinstance(node, ast.Call):
            target = node.func
            attrs = []
            while isinstance(target, ast.Attribute):
                attrs.append(target.attr)
                target = target.value
            if isinstance(target, ast.Name):
                yield target.id, list(reversed(attrs)), node.lineno
        pending.extend(ast.iter_child_nodes(node))


def _python(source, text, nodes, links):
    path = PurePosixPath(source)
    module = _module(path)
    tree = ast.parse(text)
    lines = text.split("\n")
    aliases = {}
    for item in tree.body:
        if isinstance(item, ast.ImportFrom) and not item.level and item.module:
            for alias in item.names:
                aliases[alias.asname or alias.name] = f"{item.module}.{alias.name}"
        elif isinstance(item, ast.Import):
            for alias in item.names:
                root = alias.name.split(".")[0]
                aliases[alias.asname or root] = alias.name if alias.asname else root

    def visit(body, parents=()):
        for item in body:
            if not isinstance(item, DEFINITIONS):
                continue
            names = (*parents, item.name)
            symbol = ".".join(filter(None, (module, *names)))
            nodes.append(dict(id=symbol, kind="symbol", source=source, line=item.lineno))
            owner = symbol
            if (not isinstance(item, ast.ClassDef) and item.name.startswith("test")
                    and (path.match("test_*.py") or path.match("*_test.py"))
                    and all(name.startswith("Test") for name in parents)):
                owner = "::".join((source, *names))
                nodes.append(dict(id=owner, kind="test", source=source, line=item.lineno))
                links.append((owner, symbol, "defined_by", "inferred", source, item.lineno))
            line = min([item.lineno, *(d.lineno for d in item.decorator_list)]) - 1
            while line > 0:
                match = re.fullmatch(r"\s*#\s*(implements|verifies):\s*([\w.-]+)\s*", lines[line - 1])
                if not match:
                    break
                links.append((owner, match[2], match[1], "explicit", source, line))
                line -= 1
            for root, attrs, line in _references(item.body):
                target = ".".join([aliases.get(root, f"{module}.{root}"), *attrs])
                links.append((owner, target, "calls", "inferred", source, line))
            visit(item.body, names)

    visit(tree.body)


def build_trace(root, documents, query, revision, issues):
    hashes = {path: hashlib.sha256(data).hexdigest() for path, data in documents}
    digest = hashlib.sha256(json.dumps([VERSION, str(root), hashes, issues]).encode()).hexdigest()
    nodes, links = [], []
    for source, data in documents:
        try:
            text = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
            if source.lower().endswith(".py"):
                _python(source, text, nodes, links)
            else:
                line = 1
                for section in split_sections(text):
                    heading = section["text"].partition("\n")[0]
                    if re.match(r"^ {0,3}#{1,6}\s", heading) and "{#" + section["id"] + "}" in heading:
                        nodes.append(dict(id=section["id"], kind="requirement", source=source, line=line))
                    line += section["text"].count("\n")
        except (ValueError, SyntaxError, RecursionError) as error:
            issues.append(dict(source=source, reason=type(error).__name__))

    by_id = defaultdict(list)
    for node in nodes:
        by_id[node["id"]].append(node)
    matches = by_id.get(query, [])
    if query and not matches:
        matches = [n for n in nodes if n["kind"] == "symbol" and n["id"].endswith("." + query)]
    match = "all" if query is None else "missing"
    if matches:
        match = "unique" if len(matches) == 1 else "ambiguous"
        if match == "unique":
            query = matches[0]["id"]
    short_names = Counter(n["id"].split(".")[-1] for n in nodes if n["kind"] == "symbol")
    edges = []
    for owner, target, kind, basis, source, line in sorted(set(links)):
        expected = "requirement" if basis == "explicit" else "symbol"
        if len(by_id[owner]) > 1 or len(by_id[target]) > 1:
            issues.append(dict(source=source, line=line, reason="ambiguous", target=target))
        elif not by_id[target] or by_id[target][0]["kind"] != expected:
            if basis == "explicit":
                issues.append(dict(source=source, line=line, reason="missing", target=target))
            elif kind == "calls":
                local = _module(PurePosixPath(source)) + "."
                name = target.removeprefix(local)
                if target.startswith(local) and short_names[name] > 1:
                    issues.append(dict(source=source, line=line, reason="ambiguous", target=name))
        else:
            edges.append({"from": owner, "to": target, "kind": kind, "basis": basis,
                          "source": source, "line": line})
    test_calls = []
    if query is not None:
        direct = [e for e in edges if query in (e["from"], e["to"])]
        implementations = {e["from"] for e in direct if e["kind"] == "implements" and e["to"] == query}
        test_calls = [e for e in edges if e["kind"] == "calls" and e["to"] in implementations
                      and by_id[e["from"]][0]["kind"] == "test"]
        edges = direct
    selected = {n["id"] for n in matches} | {edge[key] for edge in edges for key in ("from", "to")}
    selected.update(e["from"] for e in test_calls)
    return dict(version=VERSION, revision=digest, sources=hashes,
                match=match, previous="absent" if revision is None else "current" if revision == digest else "stale",
                status="partial" if issues else "current",
                nodes=[n for n in nodes if query is None or n["id"] in selected],
                edges=edges, test_calls=test_calls, issues=issues)
