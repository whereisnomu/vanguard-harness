"""Package reusable source, skills and docs; omit installs, credentials and runtime state."""
import argparse
import os
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDE = {".git", ".tools", ".venv", ".vanguard", "__pycache__", ".pytest_cache", ".ruff_cache", "dist"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT.parent / "vanguard-harness-template.zip"))
    args = parser.parse_args()
    output = Path(args.out).resolve()
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for directory, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in EXCLUDE and not (Path(directory) / d).is_symlink()]
            for name in sorted(files):
                path = Path(directory) / name
                if path == output or path.is_symlink() or name.endswith((".pyc", ".zip")):
                    continue
                if name.startswith(".env") and name != ".env.example":
                    continue
                archive.write(path, "vanguard-harness/" + path.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("Archive CRC verification failed")
        names = set(archive.namelist())
        for required in ("README.md", "START-HERE-RU.md", "Start Vanguard.cmd", "src/vanguard/runner.py",
                         "src/vanguard/sessions.py", "src/vanguard/launcher.py", "docs/specs/durable-local-workers.md",
                         "tests/test_continuation.py", "uv.lock", "verification.json", "legacy.manifest.json",
                         ".agents/skills/vanguard-build/SKILL.md"):
            if "vanguard-harness/" + required not in names:
                raise RuntimeError("Missing required artifact: " + required)
    print(f"Packaged {len(names)} files: {output} ({output.stat().st_size:,} bytes); CRC verified")


if __name__ == "__main__":
    main()
