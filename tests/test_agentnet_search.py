import json
from pathlib import Path

from vanguard.knowledge_catalog import catalog_files, find_documents, trace_catalog

CASES = json.loads((Path(__file__).parents[1] / "benchmarks/agentnet/cases.json").read_text(
    encoding="utf-8-sig"
))


def candidate(base, files, graph, query):
    sources = {node["id"]: node["source"] for node in graph["nodes"]}
    terms = set(query.casefold().split())
    scores = {}
    for path, body in files.items():
        if path != "AGENTS.md":
            scores[path] = sum(term in (path + " " + body).casefold() for term in terms)
    ranked = list(base)
    if query in sources:
        ranked.append(sources[query])
    ranked.extend(p for p in sorted(scores, key=lambda p: (-scores[p], p)) if scores[p])
    for _ in range(2):
        neighbors = set()
        for edge in graph["edges"]:
            pair = {sources[edge["from"]], sources[edge["to"]]}
            if pair.intersection(ranked):
                neighbors.update(pair)
        ranked.extend(sorted(neighbors))
    return list(dict.fromkeys(ranked))[:10]


def test_linked_sources(tmp_path):
    files = CASES["files"]
    for path, text in files.items():
        (tmp_path / path).write_text(text)
    result = find_documents(catalog_files(tmp_path)["catalog.xml"], "R2")
    base = [entry["source"] for entry in result["matches"]]
    ranked = candidate(base, files, trace_catalog(tmp_path), "R2")
    assert set(ranked) == {"refund.md", "other.py"}


def measure(paths, files, expected):
    data = {}
    payload = {"AGENTS.md": files["AGENTS.md"], "data": data}

    def cost():
        return len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode())

    for path in paths:
        data[path] = files[path]
        if cost() > 256:
            del data[path]
    assert cost() <= 256 and len(data) <= 10 and "AGENTS.md" not in data
    hits = len(data.keys() & set(expected))
    recall = hits / len(expected) if expected else float(not data)
    precision = hits / len(data) if data else float(not expected)
    return recall, precision, cost(), list(data)


def compare(root, split):
    files = CASES["files"]
    catalog = catalog_files(root)["catalog.xml"]
    graph = trace_catalog(root)
    rows = []
    for group, query, expected in CASES[split]:
        base = [e["source"] for e in find_documents(catalog, query)["matches"]]
        hybrid = candidate(base, files, graph, query)
        a, b = (measure(paths, files, expected) for paths in (base, hybrid))
        rows.append((group, query, a, b, b[0] < a[0] or b[1] < a[1]))
    return rows


def test_comparison(tmp_path):
    for path, text in CASES["files"].items():
        (tmp_path / path).write_text(text, encoding="utf-8")
    for split in ("dev", "heldout"):
        rows = compare(tmp_path, split)
        assert rows == compare(tmp_path, split)
        for group, query, base, hybrid, regression in rows:
            print(split, group, query, base, hybrid, regression)
        assert {row[0] for row in rows} == {"exact", "natural", "links", "ambiguous", "missing"}
        if split == "heldout":
            assert any(row[0] == "exact" and row[-1] for row in rows)


def test_common_markdown_targets(tmp_path):
    """Control for the legacy index covering Markdown only."""
    files = CASES["files"]
    for path, text in files.items():
        (tmp_path / path).write_text(text, encoding="utf-8")
    index = catalog_files(tmp_path)["catalog.xml"]
    graph = trace_catalog(tmp_path)
    for group, query, expected in CASES["heldout"]:
        targets = [p for p in expected if p.endswith(".md")]
        if expected and not targets:
            continue
        base = [e["source"] for e in find_documents(index, query)["matches"]]
        hybrid = [p for p in candidate(base, files, graph, query) if p.endswith(".md")]
        a, b = (measure(paths, files, targets) for paths in (base, hybrid))
        print("markdown", group, query, a, b)
        if group == "exact":
            assert a == b
