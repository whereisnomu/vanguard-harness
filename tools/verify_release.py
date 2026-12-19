"""Verify the branch is internally consistent and optionally inspect a wheel.

Usage:
    python tools/verify_release.py [--wheel dist/vanguard_harness-0.12.0-py3-none-any.whl]

Checks:
- pyproject.toml takes the version from src/vanguard/__init__.py (one source);
- ``vanguard --version`` prints the same version;
- packaged default config and all vanguard-* skills match the checkout;
- a given wheel carries the same version and the bundled assets.
"""

import argparse
import json
import os
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vanguard import __version__  # noqa: E402
from vanguard import paths  # noqa: E402


def verify(checkout=ROOT, wheel=None):
    checkout = Path(checkout).resolve()
    problems = []
    pyproject = tomllib.loads((checkout / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject.get("project", {})
    if "version" in project:
        problems.append("pyproject.toml must not hard-code project.version")
    if project.get("dynamic") != ["version"]:
        problems.append("pyproject.toml must declare dynamic = ['version']")
    hatch = pyproject.get("tool", {}).get("hatch", {}).get("version", {})
    if hatch.get("path") != "src/vanguard/__init__.py":
        problems.append("hatch version path must point at src/vanguard/__init__.py")

    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(checkout / "src") + os.pathsep + environment.get("PYTHONPATH", "")
    result = subprocess.run([sys.executable, "-m", "vanguard", "--version"], cwd=checkout,
                            capture_output=True, text=True, encoding="utf-8", timeout=60,
                            env=environment)
    expected = f"vanguard-harness {__version__}"
    if result.returncode != 0 or result.stdout.strip() != expected:
        problems.append(f"`vanguard --version` returned {result.returncode}: "
                        f"{result.stdout.strip() or result.stderr.strip()}")

    assets = checkout / "src" / "vanguard" / "assets"
    if not (assets / "harness.default.toml").is_file():
        problems.append("packaged harness.default.toml is missing")
    else:
        rendered = json.dumps(paths.default_config(), ensure_ascii=False)
        if "__INSTALL__" in rendered:
            problems.append("packaged default config still contains the __INSTALL__ placeholder")
        if not paths.default_config().get("profiles"):
            problems.append("packaged default config has no profiles")
    skill_dir = checkout / ".agents" / "skills"
    if not (skill_dir / "vg" / "SKILL.md").is_file():
        problems.append("checkout skill missing: vg")
    for source in sorted([*skill_dir.glob("vanguard-*/SKILL.md"), *skill_dir.glob("vg/SKILL.md")]):
        packaged = assets / "skills" / source.parent.name / "SKILL.md"
        if not packaged.is_file():
            problems.append(f"packaged skill missing: {source.parent.name}")
        elif packaged.read_bytes() != source.read_bytes():
            problems.append(f"packaged skill differs from checkout: {source.parent.name}")

    wheel_report = None
    if wheel is not None:
        wheel = Path(wheel).resolve()
        wheel_report = {"path": str(wheel)}
        if not wheel.is_file():
            problems.append(f"wheel not found: {wheel}")
        else:
            with zipfile.ZipFile(wheel) as archive:
                names = set(archive.namelist())
                metadata = next((name for name in names if name.endswith(".dist-info/METADATA")), None)
                version = None
                if metadata:
                    for line in archive.read(metadata).decode("utf-8", errors="replace").splitlines():
                        if line.startswith("Version: "):
                            version = line.split(": ", 1)[1].strip()
                            break
                wheel_report["version"] = version
                if version != __version__:
                    problems.append(f"wheel version {version!r} != package version {__version__!r}")
                for required in ("vanguard/assets/harness.default.toml", "vanguard/assets/skills/vg/SKILL.md",
                                 "vanguard/assets/skills/vanguard-orchestrator/SKILL.md",
                                 "vanguard/__main__.py", "vanguard/gate.py", "vanguard/paths.py",
                                 "vanguard/_handwriting_core/bank.py",
                                 "vanguard/assets/skills/handwriting-studio/SKILL.md"):
                    if required not in names:
                        problems.append(f"wheel is missing {required}")
    return {"ok": not problems, "version": __version__, "problems": problems,
            "wheel": wheel_report}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", default=str(ROOT))
    parser.add_argument("--wheel")
    args = parser.parse_args(argv)
    report = verify(args.checkout, args.wheel)
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
