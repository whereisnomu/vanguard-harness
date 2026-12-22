"""Run the live UI acceptance suite with the controller-provisioned toolchain."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TOOLCHAIN = ROOT / ".vanguard" / "toolchains" / "harness-outcomes-2026" / "ui"
EDGE_CANDIDATES = (
    Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)"))
    / "Microsoft/Edge/Application/msedge.exe",
    Path(os.environ.get("PROGRAMFILES", "C:/Program Files"))
    / "Microsoft/Edge/Application/msedge.exe",
)


def _prerequisite_error(toolchain):
    package_file = toolchain / "node_modules" / "@playwright" / "test" / "package.json"
    axe_file = toolchain / "node_modules" / "@axe-core" / "playwright" / "package.json"
    if not package_file.is_file() or not axe_file.is_file():
        return "required UI toolchain is unavailable (Playwright/axe packages are missing)"
    try:
        playwright = json.loads(package_file.read_text(encoding="utf-8"))
        axe = json.loads(axe_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "required UI toolchain is unavailable (package metadata is unreadable)"
    if playwright.get("version") != "1.65.1" or axe.get("version") != "4.11.0":
        return "required UI toolchain is unavailable (package versions do not match the approved pins)"
    if not any(path.is_file() for path in EDGE_CANDIDATES):
        return "required UI toolchain is unavailable (Microsoft Edge executable is missing)"
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-live", action="store_true", help="fail unless a real browser suite runs")
    parser.add_argument("--toolchain", type=Path, default=DEFAULT_TOOLCHAIN)
    args = parser.parse_args(argv)
    if not args.require_live:
        parser.error("--require-live is required; UI acceptance cannot be skipped")
    error = _prerequisite_error(args.toolchain)
    if error:
        print(error, file=sys.stderr)
        return 2
    spec = ROOT / "integrations" / "ui-acceptance" / "settings.spec.cjs"
    config = ROOT / "integrations" / "ui-acceptance" / "playwright.config.cjs"
    if not spec.is_file() or not config.is_file():
        print("required UI acceptance scenario files are unavailable", file=sys.stderr)
        return 2
    playwright = args.toolchain / "node_modules" / ".bin" / (
        "playwright.cmd" if os.name == "nt" else "playwright"
    )
    if not playwright.is_file():
        print("required UI toolchain is unavailable (Playwright CLI is missing)", file=sys.stderr)
        return 2
    completed = subprocess.run(
        [str(playwright), "test", "--config", str(config), str(spec)],
        cwd=ROOT, check=False,
    )
    return completed.returncode or 0


if __name__ == "__main__":
    raise SystemExit(main())
