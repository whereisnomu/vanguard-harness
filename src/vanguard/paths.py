"""Resolve configuration, data and asset paths for every entry point.

Package managers replace their own directory on upgrade (``uv tool``, ``pipx``,
a plain ``venv``). Mutable files must therefore never live next to the code:
code and bundled assets are read from the install root, while configuration and
state live in a user data directory. An explicit ``--config`` still wins.

Resolution order for configuration:

1. ``--config PATH``
2. ``VANGUARD_CONFIG``
3. ``./harness.toml`` in the current directory (project overrides the user)
4. ``%LOCALAPPDATA%/vanguard/harness.toml`` (``$XDG_DATA_HOME/vanguard`` elsewhere)
5. ``<install root>/harness.toml``
6. the packaged default (read-only, nothing is written)

``VANGUARD_HOME`` overrides the data directory; ``VANGUARD_INSTALL`` overrides
the install root. Both exist for tests and for unusual deployments.
"""

import os
import tomllib
from pathlib import Path

APP_NAME = "vanguard"
CONFIG_NAME = "harness.toml"
CONFIG_ENV = "VANGUARD_CONFIG"
HOME_ENV = "VANGUARD_HOME"
INSTALL_ENV = "VANGUARD_INSTALL"

# Values returned by resolve_config() as the configuration source.
ARGUMENT = "argument"
ENVIRONMENT = "environment"
USER = "user"
PROJECT = "project"
INSTALL = "install"
MISSING = "missing"

STATE_DIRNAME = ".vanguard"


def install_root():
    """Directory that holds the package plus bundled assets such as skills."""
    override = os.environ.get(INSTALL_ENV)
    if override:
        return Path(override).expanduser().resolve()
    return Path(__file__).resolve().parents[2]


def package_dir():
    return Path(__file__).resolve().parent


def is_packaged_install():
    """True when the code runs from an installer-managed site-packages tree."""
    # ``install_root()`` is the library directory above site-packages, so test
    # the package location itself rather than the root.
    package = str(package_dir()).replace("\\", "/").casefold()
    return "site-packages" in package or "dist-packages" in package or "/uv/tools/" in package


def package_assets():
    return package_dir() / "assets"


def data_root():
    """Writable directory owned by the user, outside any package manager."""
    override = os.environ.get(HOME_ENV)
    if override:
        return Path(override).expanduser().resolve()
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")
        return Path(base).expanduser().resolve() / APP_NAME
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "share"
    return (base / APP_NAME).resolve()


def user_config_path():
    return data_root() / CONFIG_NAME


def state_dir(config_dir):
    """Run history, jobs and memory for one configuration directory."""
    return Path(config_dir).expanduser().resolve() / STATE_DIRNAME


def resolve_config(explicit=None):
    """Return ``(path or None, source)`` without reading the file."""
    if explicit:
        return Path(explicit).expanduser().resolve(), ARGUMENT
    override = os.environ.get(CONFIG_ENV)
    if override:
        return Path(override).expanduser().resolve(), ENVIRONMENT
    project = Path.cwd() / CONFIG_NAME
    if project.is_file():
        return project.resolve(), PROJECT
    user = user_config_path()
    if user.is_file():
        return user, USER
    installed = install_root() / CONFIG_NAME
    if installed.is_file():
        return installed, INSTALL
    return None, MISSING


def default_config_text():
    return (package_assets() / "harness.default.toml").read_text(encoding="utf-8")


def default_config():
    """Packaged defaults, used when no harness.toml exists yet.

    Install-relative placeholders are expanded so the defaults are directly
    usable, and a machine without the bundled ``.tools`` falls back to the local
    API exactly like ``vanguard init`` does.
    """
    return tomllib.loads(render_initial_config())


def render_initial_config(root=None, token="__INSTALL__"):
    """The packaged default with its install-relative placeholders expanded."""
    root = Path(root or install_root()).resolve()
    text = default_config_text().replace(token, root.as_posix())
    if not (root / ".tools").is_dir():
        text = text.replace('default_profile = "codex_luna_max"', 'default_profile = "lmstudio"')
        text += ("\n# This installation ships no .tools directory, so the default profile is\n"
                 "# the local OpenAI-compatible API. Point profiles.* at your own executables.\n")
    return text


def skills_dir():
    """Bundled skills first, then a source checkout's ``.agents/skills``."""
    checkout = (install_root() / ".git").exists() or (install_root() / "pyproject.toml").is_file()
    candidates = ((install_root() / ".agents" / "skills", package_assets() / "skills")
                  if checkout else (package_assets() / "skills", install_root() / ".agents" / "skills"))
    for candidate in candidates:
        if (candidate / "vanguard-orchestrator" / "SKILL.md").is_file():
            return candidate
    return package_assets() / "skills"


def vanguard_skills():
    """Vanguard skills and their short ``vg`` entry point."""
    directory = skills_dir()
    if not directory.is_dir():
        return []
    return sorted(path.name for path in directory.iterdir()
                  if (path.name.startswith("vanguard-") or path.name in ("vg", "handwriting-studio"))
                  and (path / "SKILL.md").is_file())


def describe(explicit=None):
    """Resolved paths plus their sources, for ``vanguard paths`` and doctor."""
    config, source = resolve_config(explicit)
    config_dir = config.parent if config is not None else data_root()
    state = state_dir(config_dir)
    return {
        "install_root": str(install_root()),
        "package": str(package_dir()),
        "assets": str(package_assets()),
        "data_root": str(data_root()),
        "config": {"path": str(config) if config is not None else None,
                   "source": source,
                   "exists": config.is_file() if config is not None else False},
        "config_dir": str(config_dir),
        "state": str(state),
        "skills": {"dir": str(skills_dir()), "available": vanguard_skills()},
    }
