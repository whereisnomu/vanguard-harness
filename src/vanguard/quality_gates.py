"""Opt-in, change-aware quality gates for trusted project configurations."""

import json
import re
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path

from .contracts import safe_relative
from .evaluation import git_bytes
from .process import git
from .quality_architecture import check_architecture
from .quality_diagnostics import compare_diagnostics, parse_diagnostics
from .quality_licenses import check_licenses


PROFILES = {
    "python": [
        {"name": "ruff", "format": "ruff", "argv": ["{python}", "-m", "ruff", "check", "--no-cache",
                                                     "--output-format", "json", "."]},
        {"name": "ruff-format", "format": "exit", "argv": ["{python}", "-m", "ruff", "format", "--no-cache",
                                                            "--check", "--", "{changed:python}"]},
    ],
    "rust": [
        {"name": "clippy", "format": "cargo", "argv": ["cargo", "clippy", "--locked", "--all-targets",
                                                     "--message-format=json"]},
        {"name": "rustfmt", "format": "exit", "argv": ["cargo", "fmt", "--all", "--", "--check"]},
    ],
    "typescript": [
        {"name": "tsc", "format": "typescript", "argv": ["node", "./node_modules/typescript/bin/tsc",
                                                         "--noEmit", "--pretty", "false"]},
    ],
}


def _strings(value):
    return isinstance(value, list) and all(isinstance(s, str) and s and "\0" not in s for s in value)


def validate_gates(settings):
    if not isinstance(settings, dict) or set(settings) - {
            "enabled", "mode", "profiles", "checks", "architecture", "licenses", "after_edit"}:
        raise ValueError("Invalid quality gate settings")
    if (type(settings.get("enabled", False)) is not bool or type(settings.get("after_edit", False)) is not bool
            or settings.get("mode", "new") not in ("new", "strict")):
        raise ValueError("Invalid quality gate mode")
    profiles = settings.get("profiles", ["auto"])
    if not _strings(profiles) or any(p not in (*PROFILES, "auto") for p in profiles) or len(set(profiles)) != len(profiles):
        raise ValueError("Invalid quality gate profiles")
    if "auto" in profiles and len(profiles) != 1:
        raise ValueError("The auto profile cannot be combined with other profiles")
    checks = settings.get("checks", [])
    if not isinstance(checks, list):
        raise ValueError("Invalid quality gate checks")
    names = set()
    for check in checks:
        if (not isinstance(check, dict) or set(check) != {"name", "format", "argv"}
                or not isinstance(check["name"], str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", check["name"])
                or check["name"] in names or check["format"] not in ("ruff", "cargo", "typescript", "exit")
                or not _strings(check["argv"]) or not check["argv"]):
            raise ValueError("Each quality gate check requires a unique name, format and argv")
        names.add(check["name"])
    architecture = settings.get("architecture")
    if architecture is not None:
        if (not isinstance(architecture, dict) or set(architecture) - {
                "warn_lines", "max_lines", "exclude", "architecture_paths", "adr_paths"}
                or type(architecture.get("warn_lines")) is not int
                or type(architecture.get("max_lines")) is not int
                or not 0 < architecture["warn_lines"] <= architecture["max_lines"]
                or any(not _strings(architecture.get(k, [])) for k in ("exclude", "architecture_paths", "adr_paths"))
                or bool(architecture.get("architecture_paths")) != bool(architecture.get("adr_paths"))):
            raise ValueError("Invalid architecture gate policy")
    licenses = settings.get("licenses")
    if licenses is not None:
        if (not isinstance(licenses, dict) or set(licenses) - {"allow", "locks", "inventory"}
                or not _strings(licenses.get("allow")) or not licenses["allow"]
                or not _strings(licenses.get("locks")) or not licenses["locks"]
                or ("inventory" in licenses and not isinstance(licenses["inventory"], str))):
            raise ValueError("Invalid license gate policy")
        for path in licenses["locks"] + ([licenses["inventory"]] if licenses.get("inventory") else []):
            safe_relative(path)
    return settings


def _changed_python(directory, base):
    root = Path(directory).resolve()
    if not base:
        raise ValueError("Changed-file formatting requires a Git baseline")
    paths = git_bytes(root, "diff", "--no-renames", "--name-only", "-z", base, "--")
    paths += git_bytes(root, "ls-files", "--others", "--exclude-standard", "-z")
    result = []
    for raw in sorted(set(paths.split(b"\0")) - {b""}):
        name = raw.decode("utf-8", errors="surrogateescape")
        path = root / name
        if path.suffix != ".py" or not path.exists():
            continue
        if not path.resolve().is_relative_to(root) or path.is_symlink():
            raise ValueError("Changed Python source is linked outside the project")
        if path.is_file():
            result.append(name)
    return result


def resolve_checks(directory, settings, base=None):
    root = Path(directory)
    profiles = settings.get("profiles", ["auto"])
    if profiles == ["auto"]:
        baseline_names = set()
        if base:
            baseline_names = {name.decode("utf-8", errors="replace") for name in
                              git_bytes(root, "ls-tree", "--name-only", "-z", base).split(b"\0") if name}
        profiles = [name for name, manifest in (("python", "pyproject.toml"), ("rust", "Cargo.toml"),
                                               ("typescript", "tsconfig.json"))
                    if (root / manifest).is_file() or manifest in baseline_names]
    checks = [check for profile in profiles for check in PROFILES[profile]] + settings.get("checks", [])
    expanded = []
    for check in checks:
        if "{changed:python}" in check["argv"]:
            files = _changed_python(directory, base)
            if not files:
                expanded.append({**check, "skip": True})
                continue
            check = {**check, "argv": [part for arg in check["argv"]
                                       for part in (files if arg == "{changed:python}" else [arg])]}
        expanded.append(check)
    checks = expanded
    names = [check["name"] for check in checks]
    if len(set(names)) != len(names):
        raise ValueError("Duplicate quality gate check name")
    return checks


def evaluate_gates(directory, base, settings, run_candidate, run_baseline):
    """Run trusted checks. Callbacks return process.run results; baseline checkout is lazy."""
    validate_gates(settings)
    if not settings.get("enabled", False):
        return {"enabled": False, "ok": True, "checks": []}
    checks = []
    for index, check in enumerate(resolve_checks(directory, settings, base)):
        if check.get("skip"):
            checks.append({"name": check["name"], "ok": True, "status": "not_applicable"})
            continue
        result = run_candidate(check["argv"], index)
        code = result.get("code")
        unavailable = bool(result.get("timeout") or result.get("output_truncated"))
        row = {"name": check["name"], "code": code, "format": check["format"]}
        if check["format"] == "exit":
            row.update(ok=code == 0 and not result.get("timeout"), status="passed" if code == 0
                       and not result.get("timeout") else "failed")
            if not row["ok"]:
                row["output"] = result.get("output", "")[-1200:]
        else:
            parsed = parse_diagnostics(check["format"], result.get("output", ""), code, directory, unavailable)
            if not parsed["complete"]:
                row.update(ok=False, status="incomplete")
                row["output"] = result.get("output", "")[-1200:]
            elif settings.get("mode", "new") == "strict":
                ok = code == 0 and not parsed["items"]
                row.update(ok=ok, status="passed" if ok else "failed", diagnostics=parsed["items"][:200])
            elif not parsed["items"] and code == 0:
                row.update(ok=True, status="passed")
            else:
                before = run_baseline(check["argv"])
                baseline = parse_diagnostics(check["format"], before.get("output", ""), before.get("code"),
                                             before.get("_root"), bool(before.get("timeout") or before.get("output_truncated")))
                comparison = compare_diagnostics(baseline, parsed)
                row.update(ok=comparison["ok"], status="baseline" if comparison["ok"] else "failed",
                           baseline_code=before.get("code"), **{k: v for k, v in comparison.items() if k != "ok"})
                if not baseline["complete"]:
                    row["baseline_output"] = before.get("output", "")[-1200:]
        checks.append(row)
    for name, checker in (("architecture", lambda: check_architecture(directory, base, settings["architecture"])),
                          ("licenses", lambda: check_licenses(directory, settings["licenses"]))):
        if settings.get(name):
            try:
                checks.append({"name": name, **checker()})
            except (OSError, ValueError) as error:
                checks.append({"name": name, "ok": False, "status": "incomplete", "error": str(error)})
    if not checks:
        raise ValueError("Enabled quality gates did not select any checks")
    return {"enabled": True, "ok": all(row["ok"] for row in checks), "checks": checks}


@contextmanager
def baseline_runner(repo, base, execute):
    """Create an owned detached checkout only if a diagnostic needs comparison."""
    with ExitStack() as stack:
        checkout = None

        def run_baseline(argv):
            nonlocal checkout
            if checkout is None:
                if not re.fullmatch(r"[0-9a-fA-F]{40,64}", base):
                    raise ValueError("Quality baseline must be a commit OID")
                temporary = stack.enter_context(tempfile.TemporaryDirectory(prefix="vanguard-quality-"))
                checkout = Path(temporary) / "checkout"
                git(repo, "-c", "core.hooksPath=", "worktree", "add", "--detach", str(checkout), base)
                stack.callback(git, repo, "worktree", "remove", "--force", str(checkout))
            result = execute(argv, checkout)
            return {**result, "_root": str(checkout)}

        yield run_baseline


def report_feedback(report):
    return json.dumps(report, ensure_ascii=False, indent=2)[-12000:]
