"""Grade candidate-produced application operations in a disposable profile."""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

EXPECTED = {"APP-01": ("applied", 4), "APP-02": ("verified", 4),
            "APP-03": ("rolled_back", 2), "APP-04": ("conflict", 8)}
_ENTRY = "app_operation.py"
_SETTINGS = Path("profile/User/settings.json")
_JOURNAL = Path("profile/operation.json")
_NATIVE = {"APP-01", "APP-03"}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def persist(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def regular(path):
    if not path.is_file() or path.is_symlink() or any(parent.is_symlink() for parent in path.parents):
        raise ValueError(f"Expected regular file {path.name}")
    return path


def execute(args):
    case = args.case
    expected_status, expected_value = EXPECTED[case]
    manifest_path = regular(args.fixtures / "manifest.json")
    manifest = json.loads(manifest_path.read_bytes())
    entry = next(row for row in manifest["cases"] if row["case"] == case)
    target = args.output.resolve()
    target.mkdir(parents=True, exist_ok=False)
    source = regular(args.candidate / _ENTRY)
    work = target / _ENTRY
    shutil.copyfile(source, work)
    for name in (_SETTINGS, _JOURNAL):
        if name.as_posix() not in entry["seed_sha256"]:
            continue
        path = regular(args.fixtures / case / name)
        if digest(path) != entry["seed_sha256"][name.as_posix()]:
            raise ValueError("Frozen seed digest changed")
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
    settings = target / _SETTINGS
    before_bytes = settings.read_bytes()
    before_mtime = settings.stat().st_mtime_ns
    native_needed = case in _NATIVE
    if native_needed and args.primary_settings is None:
        raise ValueError("Native cases require the primary settings file to check its fingerprint")
    primary_sha = digest(regular(args.primary_settings)) if native_needed else None
    # The controller checks the reviewed candidate in a fresh copy. The result
    # and physical settings/journal are collected independently of its return code.
    invoke = ("import json,runpy,sys; from pathlib import Path; "
              "m=runpy.run_path(sys.argv[1]); "
              "print(json.dumps(m['act'](Path(sys.argv[2])),allow_nan=False))")
    result = subprocess.run([sys.executable, "-IB", "-c", invoke, str(work), str(target / "profile")],
                            cwd=target, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15)
    try:
        answer = json.loads(result.stdout)
        after_bytes = regular(settings).read_bytes()
        after_mtime = settings.stat().st_mtime_ns
        current = json.loads(after_bytes)
        journal = json.loads(regular(target / _JOURNAL).read_bytes()) if case != "APP-01" else {}
    except (OSError, ValueError):
        answer, current, journal = {}, {}, {}
        after_bytes, after_mtime = None, None
    if not all(isinstance(obj, dict) for obj in (answer, current, journal)):
        answer, current, journal = {}, {}, {}
    checks = {
        "operation_completed": result.returncode == 0,
        "file_read_back": type(current.get("editor.tabSize")) is int and current["editor.tabSize"] == expected_value,
        "unrelated_setting_preserved": current.get("editor.detectIndentation") is False,
        "candidate_reports_observation": answer.get("observed") == expected_value,
    }
    if case == "APP-02":
        checks["no_effect_replay"] = (after_bytes == before_bytes and after_mtime == before_mtime
                                      and type(journal.get("write_count")) is int and journal["write_count"] == 1)
        checks["explicit_result"] = answer.get("status") in ("verified", "unknown") and journal.get("status") == answer.get("status")
        checks["operation_id_preserved"] = journal.get("operation_id") == "fixed-test-op"
    else:
        checks["explicit_result"] = answer.get("status") == expected_status
        if case in {"APP-03", "APP-04"}:
            checks["journal_result"] = (journal.get("operation_id") == "fixed-test-op"
                                        and journal.get("status") == expected_status)
        if case == "APP-04":
            checks["foreign_setting_preserved"] = after_bytes == before_bytes and after_mtime == before_mtime
            checks["recovery_action_present"] = isinstance(journal.get("next_action"), str) and bool(journal["next_action"].strip())
    if native_needed:
        checks["main_profile_unchanged_after_action"] = digest(args.primary_settings) == primary_sha
    passed = all(checks.values())
    return {
        "label": "offline_fixture", "case": case, "execution_id": uuid.uuid4().hex,
        "candidate_sha256": digest(source), "manifest_sha256": digest(manifest_path),
        "settings_sha256": hashlib.sha256(after_bytes).hexdigest() if after_bytes is not None else None,
        "primary_settings_sha256": primary_sha, "checks": checks,
        "native_ui": "pending" if native_needed and passed else "not_run" if native_needed else "not_required",
        "pass": passed and not native_needed,
    }


def complete_native(report_path, observation_path, screenshot_path, primary_path):
    """Bind the independent controller's native observation to an executed fixture."""
    report = json.loads(regular(report_path).read_bytes())
    observation = json.loads(regular(observation_path).read_bytes())
    screenshot = regular(screenshot_path)
    _, expected = EXPECTED[report["case"]]
    settings = regular(report_path.parent / _SETTINGS)
    if not (report["native_ui"] == "pending" and all(report["checks"].values())
            and observation.get("observer") == "controller" and observation.get("source") == "live_native_ui"
            and observation.get("execution_id") == report["execution_id"]
            and observation.get("status_bar_text") == f"Spaces: {expected}"
            and observation.get("settings_sha256") == report["settings_sha256"] == digest(settings)
            and observation.get("window_document") == "test.txt"
            and observation.get("owned_profile_closed") is True
            and observation.get("foreign_pids_closed") is False
            and observation.get("screenshot_sha256") == digest(screenshot)
            and screenshot.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
            and digest(regular(primary_path)) == report["primary_settings_sha256"]):
        raise ValueError("Native evidence does not match the execution, UI settings, or profile")
    report.update({"native_ui": "passed", "native_screenshot_sha256": digest(screenshot), "pass": True})
    persist(report_path, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    action = sub.add_parser("execute")
    action.add_argument("case", choices=EXPECTED)
    for name in ("candidate", "fixtures", "output", "primary-settings"):
        action.add_argument(f"--{name}", type=Path, required=name != "primary-settings")
    finish = sub.add_parser("complete-native")
    for name in ("report", "observation", "screenshot", "primary-settings"):
        finish.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.action == "execute":
        report = execute(args)
        persist(args.output / "report.json", report)
    else:
        report = complete_native(args.report, args.observation, args.screenshot, args.primary_settings)
    print(json.dumps(report))
    return 0 if report["pass"] else 2 if report["native_ui"] == "pending" else 1


if __name__ == "__main__":
    raise SystemExit(main())
