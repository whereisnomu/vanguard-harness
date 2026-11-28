"""Narrow, privacy-conscious adapter for Google's Modern Web Guidance CLI."""

import os
import re
import shutil
import tempfile
from pathlib import Path

from .process import run


PACKAGE_VERSION = "1.0.2"
SKILL_VERSION = "2026_11_16-268fb9ea"
MAX_GUIDES = 5
MAX_GUIDE_BYTES = 40 * 1024
GUIDE_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,79}$")
SAVED_OUTPUT = re.compile(r"Output \([^\r\n]{1,80}\) saved to (.+?) to prevent CLI stdout truncation\.")


def _validate(action, value):
    if action == "search":
        if (not isinstance(value, str) or not 3 <= len(value) <= 240
                or any(ord(char) < 32 for char in value)
                or re.search(r"https?://|[/\\@]", value, re.IGNORECASE)):
            raise ValueError("Search needs a short generic query without URLs, paths, or control characters")
        words = value.split()
        if not 2 <= len(words) <= 5:
            raise ValueError("Use a focused 2–5 word English search query")
        return value
    if action == "retrieve":
        if not isinstance(value, str):
            raise ValueError("Expected comma-separated guide IDs")
        ids = [item.strip() for item in value.split(",")]
        if not 1 <= len(ids) <= MAX_GUIDES or any(not GUIDE_ID.fullmatch(item) for item in ids):
            raise ValueError(f"Use 1..{MAX_GUIDES} valid guide IDs from search results")
        return ",".join(ids)
    raise ValueError("Invalid action: use search or retrieve; legacy scans are disabled")


def _read_saved_guide(output):
    match = SAVED_OUTPUT.search(output)
    if not match:
        return output
    candidate = Path(match.group(1).strip().strip('"'))
    temp_root = Path(tempfile.gettempdir()).resolve()
    try:
        resolved = candidate.resolve(strict=True)
        if (resolved.parent != temp_root or not resolved.name.startswith("mwg-guide-")
                or resolved.suffix != ".md" or candidate.is_symlink() or not resolved.is_file()):
            raise ValueError
        size = resolved.stat().st_size
        if size > MAX_GUIDE_BYTES:
            raise ValueError
        return resolved.read_text(encoding="utf-8")
    except (OSError, UnicodeError, ValueError):
        raise RuntimeError("Modern Web Guidance output file was outside the safe temporary-file limit") from None


def guidance_environment(skills_root):
    """Prepare npm's project cache/config without passing user-level npm credentials to the CLI."""
    root = Path(skills_root).resolve().parent.parent
    npm_dir = root / ".tools"
    npm_dir.mkdir(parents=True, exist_ok=True)
    npmrc = npm_dir / "npmrc"
    global_npmrc = npm_dir / "npm-globalrc"
    npmrc.touch(exist_ok=True)
    global_npmrc.touch(exist_ok=True)
    return {"DISABLE_TELEMETRY": "1", "NPM_CONFIG_CACHE": str(npm_dir / "npm-cache"),
            "NPM_CONFIG_USERCONFIG": str(npmrc), "NPM_CONFIG_GLOBALCONFIG": str(global_npmrc),
            "npm_config_fetch_retries": "1", "npm_config_fetch_timeout": "20000"}


def modern_web_guidance(action, value, skills_root):
    """Run only pinned search/retrieve commands; no shell, scan, telemetry, or arbitrary path reads."""
    value = _validate(action, value)
    executable = shutil.which("npx.cmd" if os.name == "nt" else "npx")
    if not executable:
        raise RuntimeError("Modern Web Guidance needs Node.js 22+ with npm/npx available")

    root = Path(skills_root).resolve().parent.parent
    command = [executable, "--yes", f"modern-web-guidance@{PACKAGE_VERSION}", action, value,
               "--skill-version", SKILL_VERSION]
    env = guidance_environment(skills_root)
    result = run(command, root, timeout=120, env=env, inherit_env=False)
    if result["code"]:
        raise RuntimeError(f"Modern Web Guidance {action} failed (exit {result['code']}); inspect the run evidence")
    return {"action": action, "version": PACKAGE_VERSION, "output": _read_saved_guide(result["output"])}
