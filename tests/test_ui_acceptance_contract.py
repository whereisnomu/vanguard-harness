"""The UI outcome command must fail closed when live prerequisites are absent."""

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_require_live_reports_missing_toolchain_instead_of_skipping(tmp_path):
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "check_ui_outcomes.py"), "--require-live",
         "--toolchain", str(tmp_path / "missing-toolchain")],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )

    assert result.returncode != 0
    assert "required ui toolchain is unavailable" in (result.stdout + result.stderr).lower()
    assert "skip" not in result.stdout.lower()
