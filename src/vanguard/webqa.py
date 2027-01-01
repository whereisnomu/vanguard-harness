"""Local, bounded browser QA. Reports deliberately omit page content and URLs."""

import json
import re
import subprocess
import sys
from pathlib import Path

STATES = ("pass", "fail", "unknown")
ROLES = {"button", "link", "heading", "textbox", "checkbox", "radio", "tab", "switch",
         "combobox", "option", "alert", "status", "menuitem"}
KEYS = {"Tab", "Shift+Tab", "Enter", "Space", "Escape", "ArrowUp", "ArrowDown",
        "ArrowLeft", "ArrowRight", "Home", "End"}


def _require(condition):
    if not condition:
        raise ValueError("Invalid webqa manifest")


def _unique(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs))
    return result


def read_manifest(path):
    path = Path(path)
    _require(path.is_file() and not path.is_symlink() and not getattr(path, "is_junction", lambda: False)())
    with path.open("rb") as stream:
        raw = stream.read(65537)
    _require(len(raw) <= 65536)
    return validate_manifest(json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique))


def validate_manifest(data):
    _require(isinstance(data, dict) and data.keys() <= {
        "version", "origin", "path", "viewports", "steps", "allow_interactions", "allow_mutations",
    })
    _require(type(data.get("version")) is int and data["version"] == 1)
    origin = data.get("origin")
    match = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})", origin) if isinstance(origin, str) else None
    _require(match and int(match[1]) <= 65535)
    path = data.get("path", "/")
    _require(isinstance(path, str) and len(path) <= 512 and re.fullmatch(r"/[A-Za-z0-9_./-]*", path))
    _require(not path.startswith("//") and ".." not in path.split("/"))
    interactions = data.get("allow_interactions", False)
    mutations = data.get("allow_mutations", False)
    _require(type(interactions) is bool and type(mutations) is bool and (not mutations or interactions))
    viewports = data.get("viewports")
    _require(isinstance(viewports, list) and 1 <= len(viewports) <= 4)
    seen = set()
    for viewport in viewports:
        _require(isinstance(viewport, dict) and viewport.keys() == {"width", "height"})
        w, h = viewport["width"], viewport["height"]
        _require(type(w) is int and type(h) is int and 320 <= w <= 2560 and 480 <= h <= 1600)
        _require((w, h) not in seen)
        seen.add((w, h))
    steps = data.get("steps", [])
    _require(isinstance(steps, list) and len(steps) <= 50)
    for step in steps:
        _require(isinstance(step, dict))
        action = step.get("action")
        _require(isinstance(action, str) and action in {"visible", "hidden", "focused", "click", "fill", "press"})
        if action in {"click", "fill", "press"}:
            _require(interactions)
        if action == "press":
            _require(step.keys() == {"action", "key"} and isinstance(step["key"], str) and step["key"] in KEYS)
        else:
            fields = {"action", "role", "name"} | ({"value"} if action == "fill" else set())
            _require(step.keys() == fields and isinstance(step["role"], str) and step["role"] in ROLES)
            _require(isinstance(step["name"], str) and 0 < len(step["name"]) <= 160)
            if action == "fill":
                _require(step["role"] == "textbox" and isinstance(step["value"], str)
                         and len(step["value"]) <= 256)
    return {**data, "path": path, "steps": steps, "allow_interactions": interactions,
            "allow_mutations": mutations}


def summarize(viewports):
    return {state: sum(check["status"] == state for item in viewports for check in item["checks"])
            for state in STATES}


def render_report(viewports, fmt):
    counts = summarize(viewports)
    result = {"version": 1, "coverage": "partial", "viewports": viewports, "summary": counts}
    if fmt == "json":
        content = json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True)
    else:
        lines = ["# Vanguard Web QA", "", "Частичная проверка локального интерфейса.", ""]
        for item in viewports:
            lines.extend([f"## {item['width']} × {item['height']}", ""])
            for check in item["checks"]:
                details = ", ".join(check.get("rules", []))
                if "incomplete" in check:
                    details += ("; " if details else "") + f"manual review: {check['incomplete']}"
                lines.append(f"- {check['id']} — {check['status']}" + (f" ({details})" if details else ""))
            lines.append("")
        content = "\n".join(lines)
    return content + "\n", 1 if counts["fail"] else 3 if counts["unknown"] or not sum(counts.values()) else 0


def _validate_results(results, manifest):
    _require(isinstance(results, list) and len(results) == len(manifest["viewports"]))
    expected_steps = [f"step-{i + 1}-{step['action']}" for i, step in enumerate(manifest["steps"])]
    allowed_ids = {"navigation", "horizontal-fit", "axe", "network", *expected_steps}
    for result, viewport in zip(results, manifest["viewports"], strict=True):
        _require(isinstance(result, dict) and result.keys() == {"width", "height", "checks"})
        _require(all(type(result[k]) is int and result[k] == viewport[k] for k in ("width", "height")))
        checks = result["checks"]
        _require(isinstance(checks, list) and 1 <= len(checks) <= len(allowed_ids))
        seen = set()
        for check in checks:
            _require(isinstance(check, dict) and {"id", "status"} <= check.keys() <=
                     {"id", "status", "rules", "incomplete"})
            _require(isinstance(check["id"], str) and check["id"] in allowed_ids and check["id"] not in seen)
            _require(check["status"] in STATES)
            seen.add(check["id"])
            if "rules" in check:
                _require(check["id"] == "axe" and isinstance(check["rules"], list) and len(check["rules"]) <= 200)
                _require(all(isinstance(rule, str) and re.fullmatch(r"[a-z0-9-]{1,80}", rule)
                             for rule in check["rules"]))
            if "incomplete" in check:
                _require(check["id"] == "axe" and type(check["incomplete"]) is int
                         and 0 <= check["incomplete"] <= 1000)
        if any(c["id"] == "navigation" and c["status"] == "fail" for c in checks):
            _require(seen == {"navigation", "network"})
        else:
            _require(seen == allowed_ids)
    return results


def execute(manifest, runtime):
    runner = Path(__file__).parent / "assets/webqa-runner.cjs"
    try:
        proc = subprocess.run(["node", str(runner), str(Path(runtime).resolve())],
                              input=json.dumps(manifest), text=True, encoding="utf-8",
                              capture_output=True, timeout=180, check=False)
        if proc.returncode:
            raise ValueError("Browser runtime unavailable")
        return _validate_results(json.loads(proc.stdout), manifest)
    except (OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired):
        return [{**v, "checks": [{"id": "runtime", "status": "unknown"}]}
                for v in manifest["viewports"]]


def run(args):
    try:
        manifest = read_manifest(args.manifest)
        if args.output and Path(args.output).exists():
            raise FileExistsError("Output already exists")
        results = execute(manifest, args.runtime)
        content, code = render_report(results, args.format)
        if args.output:
            with Path(args.output).open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(content)
        else:
            sys.stdout.buffer.write(content.encode("utf-8"))
        return code
    except (ValueError, TypeError, KeyError, OSError, RecursionError):
        print("Invalid webqa input or output", file=sys.stderr)
        return 2
