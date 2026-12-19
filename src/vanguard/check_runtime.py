"""Optional offline container execution for controller-owned checks."""

import contextlib
import os
import re
import shutil
import stat
import tempfile
import uuid
from pathlib import Path

from .evaluation import git_bytes, is_link
from .process import run


def validate_check_settings(settings):
    if not isinstance(settings, dict):
        raise ValueError("checks settings must be a table")
    backend = settings.get("backend", "native")
    if backend not in ("native", "container"):
        raise ValueError("checks.backend must be native or container")
    if backend == "container":
        image = settings.get("image")
        if (not isinstance(image, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/:@-]{0,255}", image)
                or ".." in image):
            raise ValueError("checks.image must be a local Docker image reference")
        if settings.get("inherit_env", False):
            raise ValueError("Container checks cannot inherit the host environment")
    return backend


def check_policy(settings, inherit_env=False):
    backend = validate_check_settings(settings)
    if backend == "container" and inherit_env:
        raise ValueError("Container checks cannot inherit the host environment")
    return {"backend": backend, "image": settings.get("image") if backend == "container" else None,
            "inherit_env": bool(inherit_env)}


def _local_docker():
    endpoint = "npipe:////./pipe/docker_engine" if os.name == "nt" else "unix:///var/run/docker.sock"
    return ["docker", "--host", endpoint]


def _private(parts):
    return any(part.casefold().startswith(".env") or part.casefold() in
               {".git", ".vanguard", ".venv", ".tools", ".ssh", ".aws", "node_modules", "__pycache__"}
               or part.casefold().endswith((".pem", ".key", ".p12", ".pfx", ".sqlite3"))
               for part in parts)


@contextlib.contextmanager
def snapshot_workspace(directory):
    """Copy Git-visible files without Git metadata, private paths or links."""
    root = Path(directory).resolve()
    names = git_bytes(root, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
    with tempfile.TemporaryDirectory(prefix="vanguard-check-") as temporary:
        target = Path(temporary)
        target.chmod(0o755)
        total = 0
        for raw in sorted(set(names.split(b"\0")) - {b""}):
            relative = Path(raw.decode("utf-8"))
            if relative.is_absolute() or relative.drive or ".." in relative.parts:
                raise ValueError("Unsafe path in check snapshot")
            if _private(relative.parts):
                continue
            source = root
            try:
                for part in relative.parts:
                    source /= part
                    if is_link(source.lstat()):
                        raise ValueError("Linked paths are not supported in check snapshots")
            except FileNotFoundError:
                continue
            info = source.stat()
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("Non-file path in check snapshot")
            total += info.st_size
            if total > 512 * 1024 * 1024:
                raise ValueError("Check snapshot exceeds 512 MiB")
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            for parent in destination.parent.parents:
                if parent == target.parent:
                    break
                parent.chmod(0o755)
            destination.parent.chmod(0o755)
            shutil.copyfile(source, destination)
            destination.chmod(0o755 if info.st_mode & 0o111 else 0o644)
        yield target


def run_container_check(argv, directory, timeout, settings, *, log_root=None, log_secrets=(), cancel=None):
    validate_check_settings({**settings, "backend": "container"})
    command = ["python" if part == "{python}" else part for part in argv]
    if not command or not command[0] or command[0].startswith("-"):
        raise ValueError("Invalid container check command")
    name = "vanguard-check-" + uuid.uuid4().hex
    with snapshot_workspace(directory) as snapshot:
        source = str(snapshot)
        if any(c in source for c in ",\r\n"):
            raise ValueError("Unsupported Docker mount path")
        docker = [*_local_docker(), "run", "--rm", "--name", name, "--pull=never", "--network", "none",
                  "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                  "--pids-limit", "128", "--memory", "1g", "--user", "65534:65534",
                  "--tmpfs", "/tmp:rw,nosuid,nodev,size=256m",
                  "--mount", f"type=bind,source={source},target=/workspace,readonly",
                  "--workdir", "/workspace", "--env", "PYTHONDONTWRITEBYTECODE=1",
                  "--env", "HOME=/tmp", "--entrypoint", command[0], settings["image"], *command[1:]]
        options = {"log_root": log_root, "log_secrets": log_secrets} if log_root is not None else {}
        if cancel is not None:
            options["cancel"] = cancel
        result = run(docker, directory, timeout, inherit_env=False, **options)
        if result.get("timeout") or result.get("cancelled"):
            cleanup = run([*_local_docker(), "rm", "--force", name], directory, 20, inherit_env=False)
            if cleanup["code"]:
                result["output"] += "\nContainer cleanup could not be confirmed: " + name
        return result
