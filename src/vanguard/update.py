"""Check the upstream Vanguard repository for a newer release and update this install."""

import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, paths
from .process import git, run

REPOSITORY = "whereisnomu/vanguard-harness"
REPOSITORY_ENV = "VANGUARD_UPDATE_REPOSITORY"
RELEASE_URL = "https://api.github.com/repos/{repository}/releases/latest"
VERSION_RE = re.compile(r"^v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:[-+].*)?$")


def parse_version(value):
    """Parse ``v0.12.2`` / ``0.12`` / ``0.12.2-rc.1`` into an integer tuple."""
    if not isinstance(value, str):
        raise ValueError(f"Not a version string: {value!r}")
    match = VERSION_RE.fullmatch(value.strip())
    if not match:
        raise ValueError(f"Not a version string: {value!r}")
    return tuple(int(part or 0) for part in match.groups())


def fetch_json(url, timeout=10):
    """GET one JSON document with a bounded timeout; tests replace this function."""
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": f"vanguard-harness/{__version__}",
    })
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def check_for_update(current=__version__, repository=None, fetch=None, timeout=10):
    """Return the local/upstream comparison without modifying anything."""
    repository = repository or os.environ.get(REPOSITORY_ENV) or REPOSITORY
    url = RELEASE_URL.format(repository=repository)
    result = {"current": current, "latest": None, "status": "unknown",
              "repository": repository, "url": url, "error": None}
    try:
        current_version = parse_version(current)
        document = (fetch or fetch_json)(url, timeout)
        if not isinstance(document, dict):
            raise ValueError("Release response is not a JSON object")
        tag = document.get("tag_name") or document.get("name")
        latest = tag if isinstance(tag, str) and tag.strip() else None
        if latest is None:
            raise ValueError("Release response has no tag_name")
        latest_version = parse_version(latest)
        result["latest"] = latest
        result["status"] = "update-available" if latest_version > current_version else "up-to-date"
    except (OSError, ValueError, KeyError, TypeError, urllib.error.URLError,
            urllib.error.HTTPError) as error:
        result["error"] = f"{type(error).__name__}: {error}"
    result["checked_at"] = datetime.now(timezone.utc).isoformat()
    return result


def installation_mode(root=None):
    """``checkout`` for a Git worktree (``.git`` file or directory), else ``package``."""
    target = Path(root or paths.install_root()).expanduser().resolve()
    return "checkout" if (target / ".git").exists() else "package"


def _package_manager(package_dir):
    normalized = str(package_dir).replace("\\", "/").casefold()
    if "/uv/tools/" in normalized:
        return "uv"
    if "/pipx/venvs/" in normalized:
        return "pipx"
    return "pip"


def build_update_plan(root=None, package_dir=None, python=None, latest=None):
    """Describe how to update this installation; never mutates anything."""
    target = Path(root or paths.install_root()).expanduser().resolve()
    mode = installation_mode(target)
    plan = {"mode": mode, "automatic": False, "argv": None, "instructions": []}
    if mode == "checkout":
        dirty = git(target, "status", "--porcelain")
        branch = git(target, "branch", "--show-current")
        if dirty:
            plan["instructions"] = [
                "Commit or stash local changes, then run: git pull --ff-only",
            ]
            return plan
        if not branch:
            plan["instructions"] = ["Detached HEAD; check out a branch, then run: git pull --ff-only"]
            return plan
        plan["automatic"] = True
        plan["argv"] = ["git", "-C", str(target), "pull", "--ff-only"]
        return plan
    package = package_dir or paths.package_dir()
    manager = _package_manager(package)
    version = latest[1:] if isinstance(latest, str) and latest[:1] in ("v", "V") else latest
    specification = f"vanguard-harness=={version}" if version else "vanguard-harness"
    if manager == "uv":
        plan["argv"] = ["uv", "tool", "upgrade", "vanguard-harness"]
    elif manager == "pipx":
        plan["argv"] = ["pipx", "upgrade", "vanguard-harness"]
    else:
        plan["argv"] = [python or sys.executable, "-m", "pip", "install", "--upgrade", specification]
    plan["automatic"] = True
    plan["manager"] = manager
    return plan


def run_update(repository=None, check_only=False, dry_run=False, current=__version__,
               root=None, package_dir=None, fetch=None, runner=None, python=None):
    """Check upstream, then update when a newer release exists and updating is safe."""
    check = check_for_update(current=current, repository=repository, fetch=fetch)
    result = {"status": check["status"], "check": check, "updated": False}
    if check_only or check["status"] != "update-available":
        return result
    plan = build_update_plan(root=root, package_dir=package_dir, python=python,
                             latest=check["latest"])
    result["plan"] = plan
    if not plan["automatic"]:
        result["status"] = "manual"
        return result
    if dry_run:
        result["status"] = "planned"
        return result
    execute = runner or run
    target = Path(root or paths.install_root()).expanduser().resolve()
    outcome = execute(plan["argv"], str(target), 600, inherit_env=True)
    result["update"] = {"argv": plan["argv"], "code": outcome["code"],
                        "output": outcome.get("output", "")[-4000:]}
    result["updated"] = outcome["code"] == 0
    result["status"] = "updated" if result["updated"] else "update-failed"
    return result
