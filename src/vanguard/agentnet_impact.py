"""Bounded traversal from changes to callers and requirement links."""

import hashlib
import os
from collections import defaultdict, deque
from dataclasses import dataclass, field


@dataclass(frozen=True)
class _Observation:
    test: str
    revision: str
    code: int
    status: str
    project_hash: str = field(repr=False)
    test_hash: str = field(repr=False)


def observation(before, after, test, result, root):
    argv = result["argv"]
    code = result["code"]
    status = {0: "passed", 1: "failed"}.get(code)
    lines = result["output"].splitlines()
    if (argv[1:] != ["-m", "pytest", "-q", "-rA", test]
            or not status or result.get("stop_reason") or result.get("output_truncated")
            or not lines or not lines[-1].startswith(f"1 {status} in ")
            or not any(line.partition(" - ")[0] == f"{status.upper()} {test}" for line in lines)
            or sum(n["kind"] == "test" and n["id"] == test for n in before["nodes"]) != 1):
        raise ValueError("Expected one completed pytest case with matching node ID")
    if (before["revision"] != after["revision"]
            or before["issues"] or after["issues"]):
        status = "stale"
    project_hash = hashlib.sha256(os.path.normcase(str(root)).encode()).hexdigest()
    test_hash = before["sources"][test.partition("::")[0]]
    return _Observation(test, before["revision"], code, status, project_hash, test_hash)


def compare_observations(baseline, candidate):
    """Compare two controller-observed executions of the same unchanged test."""
    if not isinstance(baseline, _Observation) or not isinstance(candidate, _Observation):
        raise ValueError("Supply only trusted observe_pytest results")
    result = dict(test=baseline.test, baseline=baseline.status, candidate=candidate.status)
    if baseline.project_hash != candidate.project_hash:
        reason = "project_changed"
    elif baseline.test != candidate.test:
        reason = "test_changed"
    elif baseline.test_hash != candidate.test_hash:
        reason = "test_changed"
    elif "stale" in (baseline.status, candidate.status):
        reason = "stale_observation"
    else:
        status = {("passed", "passed"): "preserved", ("passed", "failed"): "regression",
                  ("failed", "passed"): "fixed", ("failed", "failed"): "still_failing"}
        return dict(result, status=status[baseline.status, candidate.status])
    return dict(result, status="incomparable", reason=reason)


def impact(trace, query, limit, evidence):
    if not 1 <= limit <= 500:
        raise ValueError("impact limit must be between 1 and 500")
    nodes = defaultdict(list)
    for node in trace["nodes"]:
        nodes[node["id"]].append(node)
    if query in trace["sources"]:
        roots = [n for n in trace["nodes"] if n["source"] == query]
        match = "file"
    else:
        roots = nodes.get(query, []) or [
            n for n in trace["nodes"]
            if n["kind"] == "symbol" and n["id"].endswith("." + query)
        ]
        match = "missing" if not roots else "unique" if len(roots) == 1 else "ambiguous"
        if match == "ambiguous":
            roots = []

    adjacent = defaultdict(list)
    for edge in trace["edges"]:
        adjacent[edge["to"]].append((edge["from"], edge))
        if edge["basis"] == "explicit":
            adjacent[edge["from"]].append((edge["to"], edge))

    latest = {}
    for record in evidence:
        if not isinstance(record, _Observation):
            raise ValueError("Supply only trusted observe_pytest results")
        latest[record.test] = record
    seen = set()
    queue = deque()
    affected = []
    truncated = False
    issues = trace["issues"].copy()

    def enqueue(key, path):
        nonlocal truncated
        if key in seen:
            return
        if len(seen) >= limit:
            truncated = True
            return
        seen.add(key)
        if len(nodes[key]) != 1:
            issues.append(dict(reason="ambiguous", target=key))
            return
        queue.append((key, path))

    for root in roots:
        enqueue(root["id"], [])
        if truncated:
            break
    while queue:
        key, path = queue.popleft()
        item = dict(nodes[key][0], path=path)
        if item["kind"] == "test":
            record = latest.get(key)
            item["evidence"] = {"status": "absent"}
            if record:
                item["evidence"] = dict(test=record.test, revision=record.revision,
                                        code=record.code, status=record.status)
                if record.revision != trace["revision"] or trace["issues"]:
                    item["evidence"]["status"] = "stale"
        affected.append(item)
        if not truncated:
            for target, edge in adjacent[key]:
                enqueue(target, [*path, edge])
                if truncated:
                    break
    partial = truncated or issues or match in ("missing", "ambiguous")
    return dict(query=query, match=match, revision=trace["revision"], previous=trace["previous"],
                status="partial" if partial else "current", issues=issues,
                truncated=truncated, affected=affected)
