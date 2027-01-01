"""Project-configured quality checks, changed-line coverage and benchmark comparisons."""

import json
import math
import re
from pathlib import Path

from .contracts import safe_relative
from .evaluation import git_bytes


def _number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _argv(value):
    if (not isinstance(value, list) or not value
            or any(not isinstance(part, str) or not part or "\0" in part for part in value)):
        raise ValueError("Quality commands must be nonempty argv arrays")


def validate_quality(settings):
    settings = settings or {}
    if not isinstance(settings, dict) or set(settings) - {
            "after_edit_checks", "task_checks", "final_checks", "coverage", "benchmarks", "eval_manifest", "gates"}:
        raise ValueError("Invalid quality settings")
    if "gates" in settings:
        from .quality_gates import validate_gates

        validate_gates(settings["gates"])
    if "eval_manifest" in settings:
        safe_relative(settings["eval_manifest"])
    for key in ("after_edit_checks", "task_checks", "final_checks"):
        checks = settings.get(key, [])
        if not isinstance(checks, list):
            raise ValueError("Quality checks must be a list")
        for check in checks:
            if not isinstance(check, dict) or set(check) != {"name", "argv"} or not check["name"]:
                raise ValueError("Each quality check requires name and argv")
            _argv(check["argv"])
    coverage = settings.get("coverage")
    if coverage is not None:
        if not isinstance(coverage, dict) or set(coverage) - {"argv", "minimum", "suffixes"}:
            raise ValueError("Invalid coverage settings")
        _argv(coverage.get("argv"))
        if "{coverage_file}" not in coverage["argv"] or not _number(coverage.get("minimum")) or coverage["minimum"] > 100:
            raise ValueError("Coverage needs a {coverage_file} argument and minimum in 0..100")
        suffixes = coverage.get("suffixes", [".py"])
        if not isinstance(suffixes, list) or not suffixes or any(
                not isinstance(s, str) or not s.startswith(".") for s in suffixes):
            raise ValueError("Invalid coverage suffixes")
    benchmarks = settings.get("benchmarks", [])
    if not isinstance(benchmarks, list):
        raise ValueError("Benchmarks must be a list")
    for bench in benchmarks:
        if not isinstance(bench, dict) or set(bench) != {"name", "argv", "baseline", "max_regression"}:
            raise ValueError("Invalid benchmark settings")
        _argv(bench["argv"])
        safe_relative(bench["baseline"])
        limits = bench["max_regression"]
        if ("{benchmark_file}" not in bench["argv"] or not isinstance(limits, dict) or not limits
                or any(not isinstance(k, str) or not _number(v) for k, v in limits.items())):
            raise ValueError("Benchmark needs {benchmark_file} and nonnegative regression ratios")
    return settings


def git_document(repo, revision, path):
    safe_relative(path)
    if not re.fullmatch(r"[a-fA-F0-9]{40,64}", revision):
        raise ValueError("Expected a commit OID for quality baseline")
    data = git_bytes(repo, "cat-file", "blob", f"{revision}:{path}")
    if len(data) > 2 * 1024 * 1024:
        raise ValueError("Quality baseline exceeds 2 MiB")
    return json.loads(data.decode("utf-8-sig"))


def load_evals(repo, manifest, revision=None):
    """Load a project-owned suite of task, prompt and skill regression checks."""
    from .plan_revision import read_document

    safe_relative(manifest)
    root = Path(repo).resolve()
    path = (root / manifest).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Eval manifest escapes the project")
    suite = git_document(root, revision, manifest) if revision else read_document(path)
    if not isinstance(suite, dict) or suite.get("version") != 1:
        raise ValueError("Expected eval manifest version 1")
    cases = suite.get("cases")
    if not isinstance(cases, list) or not 1 <= len(cases) <= 100:
        raise ValueError("Expected 1..100 eval cases")
    names = set()
    for case in cases:
        if (not isinstance(case, dict) or set(case) != {"id", "kind", "argv"}
                or not isinstance(case["id"], str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", case["id"])
                or case["id"] in names or case["kind"] not in ("task", "prompt", "skill")):
            raise ValueError("Invalid or duplicate eval case")
        _argv(case["argv"])
        names.add(case["id"])
    return cases


def changed_lines(directory, base, suffixes):
    names = git_bytes(directory, "diff", "--no-renames", "--name-only", "-z", "--diff-filter=AM", base, "--")
    result = {}
    for raw in names.split(b"\0"):
        if not raw:
            continue
        name = raw.decode("utf-8", errors="surrogateescape")
        if not any(name.endswith(suffix) for suffix in suffixes):
            continue
        diff = git_bytes(directory, "--literal-pathspecs", "diff", "--no-ext-diff", "--no-renames",
                         "--unified=0", base, "--", name).decode("utf-8", errors="replace")
        lines = set()
        for match in re.finditer(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", diff, re.MULTILINE):
            start, count = int(match[1]), int(match[2]) if match[2] is not None else 1
            lines.update(range(start, start + count))
        if lines:
            result[name] = lines
    return result


def changed_coverage(changes, coverage, suffixes=(".py",)):
    files = coverage.get("files")
    if not isinstance(files, dict):
        raise ValueError("Invalid coverage JSON")
    normalized = {str(name).replace("\\", "/").removeprefix("./"): value for name, value in files.items()}
    covered = total = 0
    for name, lines in changes.items():
        if not any(name.endswith(s) for s in suffixes):
            continue
        entry = normalized.get(name)
        if not isinstance(entry, dict):
            raise ValueError(f"Coverage missing for changed file: {name}")
        executed, missing = entry.get("executed_lines"), entry.get("missing_lines")
        if (not isinstance(executed, list) or not isinstance(missing, list)
                or any(type(n) is not int or n < 1 for n in executed + missing)):
            raise ValueError("Invalid coverage line numbers")
        hit, executable = set(executed), set(executed) | set(missing)
        covered += len(lines & hit)
        total += len(lines & executable)
    return {"covered": covered, "total": total, "percent": 100 * covered / total if total else None}


def compare_benchmarks(baseline, candidate, limits):
    if not all(isinstance(item, dict) for item in (baseline, candidate, limits)) or not limits:
        raise ValueError("Benchmark metrics and limits must be objects")
    results = {}
    for key, limit in limits.items():
        before, after = baseline.get(key), candidate.get(key)
        if not _number(before) or before == 0 or not _number(after) or not _number(limit):
            raise ValueError(f"Invalid or missing benchmark metric: {key}")
        regression = (after - before) / before
        results[key] = {"baseline": before, "candidate": after, "regression": regression,
                        "ok": regression <= limit}
    return {"ok": all(item["ok"] for item in results.values()), "metrics": results}
