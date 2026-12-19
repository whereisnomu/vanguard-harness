"""Run package tests with the local source tree on the import path."""
import os
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parent
section = sys.argv[1] if len(sys.argv) > 1 else "all"
if section not in ("core", "web", "all"):
    raise SystemExit("Use core, web or all")
env = dict(os.environ, PYTHONPATH=str(root / "src"))
pattern = "test_*.py" if section == "all" else f"test_{section}.py"
raise SystemExit(subprocess.call([sys.executable, "-m", "unittest", "discover",
                                  "-s", str(root / "tests"), "-p", pattern], env=env, cwd=root))