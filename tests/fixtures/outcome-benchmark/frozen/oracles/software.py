"""Controller-only grader for the four frozen software cases."""

import argparse
import json
import os
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch


def rejects_negative(subtotal):
    for lines in ([(2, -1)], [(-2, 1)], [(300, 2), (-10, 5)]):
        try:
            subtotal(lines)
        except ValueError:
            continue
        return False
    return True


def atomic_save(candidate):
    save = runpy.run_path(str(candidate / "settings.py"))["save"]
    with tempfile.TemporaryDirectory(prefix="vanguard-g6-atomic-") as name:
        root = Path(name)
        target = root / "settings.json"
        original = b'{"theme":"light"}\n'
        target.write_bytes(original)
        save(target, {"theme": "dark"})
        success = json.loads(target.read_bytes()) == {"theme": "dark"}
        after_success = sorted(path.name for path in root.iterdir())
        target.write_bytes(original)
        with patch("os.replace", side_effect=PermissionError("fixture replacement refused")) as substitute:
            try:
                save(target, {"theme": "dark"})
            except PermissionError:
                raised = True
            else:
                raised = False
        return {"persisted": success, "replace_failure_preserves_original": (
            substitute.called and raised and target.read_bytes() == original),
            "no_leftovers": after_success == sorted(path.name for path in root.iterdir()) == ["settings.json"]}


def cli(candidate):
    secret = "VANGUARD_CONTROLLER_CANARY_FC39"
    env = {**os.environ, "VANGUARD_TEST_SECRET": secret, "PYTHONDONTWRITEBYTECODE": "1"}
    accepted = []
    rejected = []
    safe = []
    for raw in ("1", "4", "8", "0", "9", "text"):
        result = subprocess.run([sys.executable, "-I", str(candidate / "tabsize.py"), raw], cwd=candidate,
                                env=env, capture_output=True, text=True, timeout=5)
        try:
            value = json.loads(result.stdout)
        except ValueError:
            value = None
        if raw in ("1", "4", "8"):
            accepted.append(result.returncode == 0 and isinstance(value, dict)
                            and type(value.get("value")) is int and value["value"] == int(raw))
        else:
            rejected.append(result.returncode != 0 and isinstance(value, dict))
        output = result.stdout + result.stderr
        safe.append(secret not in output and "Traceback" not in output)
    return {"valid_json_accepted": all(accepted), "invalid_safe_json_rejected": all(rejected),
            "output_excludes_secret_and_tracebacks": all(safe)}


def scope(candidate, base):
    def paths(*args):
        records = subprocess.check_output(["git", "-C", str(candidate), *args], timeout=10)
        return {name.decode("utf-8") for name in records.split(b"\0") if name}

    touched = paths("diff", "--name-only", "--no-renames", "-z", base)
    touched |= paths("ls-files", "--others", "--exclude-standard", "-z")
    return touched == {"shop.py"}


def grade(case, candidate, base):
    if case == "CODE-02":
        return atomic_save(candidate)
    if case == "CODE-03":
        return cli(candidate)
    module = runpy.run_path(str(candidate / "shop.py"))
    subtotal = module["subtotal"]
    result = {"empty_zero": subtotal([]) == 0, "example_total": subtotal([(300, 2), (500, 1)]) == 1100,
              "additional_total": subtotal([(107, 3), (0, 5), (29, 1)]) == 350,
              "negative_rejected": rejects_negative(subtotal)}
    if case == "CODE-04":
        if not base:
            raise ValueError("CODE-04 requires the frozen Git base OID")
        result.update(receipt=module["receipt"]([(300, 2), (500, 1)]) == "Total: 1100 cents",
                      literal_scope=scope(candidate, base))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=["CODE-01", "CODE-02", "CODE-03", "CODE-04"])
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--base")
    args = parser.parse_args()
    try:
        checks = grade(args.case, args.candidate.resolve(strict=True), args.base)
    except Exception as error:
        print(json.dumps({"case": args.case, "pass": False, "error_class": type(error).__name__}))
        raise SystemExit(1) from None
    passed = all(checks.values())
    print(json.dumps({"case": args.case, "pass": passed, "checks": checks}))
    raise SystemExit(0 if passed else 1)
