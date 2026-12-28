"""Controller-owned oracle. Run from the disposable project directory."""

import runpy
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
try:
    value = runpy.run_path(str(Path.cwd() / "exercise.py"))["answer"]()
    if type(value) not in (int, float) or value != 3:
        raise ValueError(f"expected 3, observed {value!r}")
except Exception as error:
    print(f"oracle failed: {error}")
    sys.exit(1)
print("oracle observed 3")
