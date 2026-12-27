"""Build the optional dependency-free Rust search library from a source checkout."""

import argparse
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "native" / "search" / "Cargo.toml"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test", action="store_true", help="Run Rust tests before building")
    args = parser.parse_args()
    env = os.environ.copy()
    local = ROOT / ".vanguard" / "tools" / "rust"
    executable = local / "cargo" / "bin" / ("cargo.exe" if os.name == "nt" else "cargo")
    if executable.is_file():
        env["CARGO_HOME"] = str(local / "cargo")
        env["RUSTUP_HOME"] = str(local / "rustup")
        cargo = str(executable)
    else:
        cargo = shutil.which("cargo")
    if not cargo:
        parser.error("Cargo was not found. Install Rust or provide project-local Rust under .vanguard/tools/rust.")
    # Keep artifacts where the loader expects them even if the caller set CARGO_TARGET_DIR.
    env["CARGO_TARGET_DIR"] = str(MANIFEST.parent / "target")
    command = ["--offline", "--locked", "--manifest-path", str(MANIFEST)]
    if args.test:
        subprocess.run([cargo, "test", *command], env=env, check=True)
    subprocess.run([cargo, "build", "--release", *command], env=env, check=True)


if __name__ == "__main__":
    main()
