"""Use the approved Edge oracle on a copied candidate UI with controller-owned goldens."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FIXTURE = Path("tests/fixtures/outcome-ui")
ACCEPTANCE = Path("integrations/ui-acceptance")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def grade(args):
    config = args.controller / ACCEPTANCE / "playwright.config.cjs"
    spec = args.controller / ACCEPTANCE / "settings.spec.cjs"
    dependencies = args.toolchain / "node_modules"
    runner = dependencies / "@playwright/test/cli.js"
    actual = {
        key: json.loads((dependencies / key / "package.json").read_text(encoding="utf-8"))["version"]
        for key in ("@playwright/test", "@axe-core/playwright")
    }
    if actual != {"@playwright/test": "1.65.1", "@axe-core/playwright": "4.11.0"}:
        raise ValueError("Pinned browser toolchain mismatch")
    approval = json.loads(args.approval.read_text(encoding="utf-8-sig"))
    expected = {row["label"]: row["sha256"] for row in approval["baselines"]}
    if len(expected) != 9 or any(digest(args.baselines / f"{label}.png") != sha
                                for label, sha in expected.items()):
        raise ValueError("Approved browser baseline digest mismatch")
    args.evidence.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="vanguard-g6-browser-", ignore_cleanup_errors=True) as directory:
        root = Path(directory)
        staged = root / FIXTURE
        staged.mkdir(parents=True)
        candidate_sha = {}
        for name in ("app.py", "index.html"):
            file = args.candidate / FIXTURE / name
            if not file.is_file() or file.is_symlink():
                raise ValueError(f"Missing regular fixture file: {name}")
            shutil.copyfile(file, staged / name)
            candidate_sha[name] = digest(staged / name)
        scripts = root / ACCEPTANCE
        scripts.mkdir(parents=True)
        for file in (config, spec):
            shutil.copyfile(file, scripts / file.name)
        artifacts = args.evidence / "browser"
        environment = dict(os.environ, NODE_PATH=str(dependencies), PYTHONPATH=str(args.controller / "src"),
                           VANGUARD_PYTHON=sys.executable, VANGUARD_UI_HEADED="0",
                           VANGUARD_UI_ARTIFACTS=str(artifacts), VANGUARD_UI_BASELINES=str(args.baselines),
                           PYTHONDONTWRITEBYTECODE="1")
        command = ["node", str(runner), "test", "--config", str(scripts / config.name),
                   f"--output={args.evidence / 'playwright'}"]
        result = subprocess.run(command, cwd=root, env=environment, capture_output=True, timeout=100)
        (args.evidence / "playwright.log").write_bytes(result.stdout + b"\n" + result.stderr)
    observations = {}
    for file in sorted(artifacts.glob("*/*/environment.json")):
        label = file.parent.name
        observation = json.loads(file.read_text(encoding="utf-8"))
        observations[label] = {
            "image_sha256": digest(file.parent / "screen.png"),
            "edge": observation["edgeVersion"],
            "geometry": json.loads((file.parent / "geometry.json").read_text(encoding="utf-8")),
            "axe_violations": len(json.loads((file.parent / "axe.json").read_text(encoding="utf-8"))["violations"]),
            "matches_baseline": observation["baseline"] == "match",
        }
    complete = result.returncode == 0 and expected.keys() == observations.keys()
    baseline_pass = complete and all(observations[label]["image_sha256"] == sha for label, sha in expected.items())
    return {"label": "live_browser", "case": args.case, "pass": complete and (baseline_pass or args.case != "UI-04"),
            "process_exit": result.returncode, "candidate_sha256": candidate_sha,
            "oracle_sha256": {"config": digest(config), "spec": digest(spec)},
            "toolchain": actual, "baseline_pass": baseline_pass, "observations": observations}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=["UI-01", "UI-02", "UI-03", "UI-04"])
    for arg in ("candidate", "controller", "toolchain", "approval", "baselines", "evidence"):
        parser.add_argument(f"--{arg}", type=lambda value: Path(value).resolve(), required=True)
    args = parser.parse_args()
    report = grade(args)
    (args.evidence / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "observations"}))
    raise SystemExit(0 if report["pass"] else 1)
