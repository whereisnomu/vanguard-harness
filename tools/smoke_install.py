"""Install a built wheel into a clean venv and smoke-test the installed CLI/MCP.

The venv and its user directories use Cyrillic names so the check catches the
same Windows encoding problems that the 0.11 review found. All home, config and
state paths are redirected into one temporary directory; the real user profile
is never touched.

Usage:
    python tools/smoke_install.py --wheel dist/vanguard_harness-0.12.0-py3-none-any.whl
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIN_PYTHON = (3, 12)


class SmokeError(RuntimeError):
    pass


def wheel_version(wheel):
    """Read the distribution version from a wheel's METADATA file."""
    wheel = Path(wheel)
    with zipfile.ZipFile(wheel) as archive:
        metadata = next((name for name in archive.namelist()
                         if name.endswith(".dist-info/METADATA")), None)
        if metadata is None:
            raise SmokeError(f"Wheel has no METADATA: {wheel}")
        for line in archive.read(metadata).decode("utf-8", errors="replace").splitlines():
            if line.startswith("Version: "):
                return line.split(": ", 1)[1].strip()
    raise SmokeError(f"Wheel METADATA has no Version: {wheel}")


def _venv_python(venv):
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _run(argv, *, cwd, env=None, timeout=180):
    result = subprocess.run([str(part) for part in argv], cwd=str(cwd), env=env,
                            capture_output=True, text=True, encoding="utf-8", errors="replace",
                            timeout=timeout, check=False)
    if result.returncode != 0:
        detail = (result.stdout or "").strip()[-2000:] + "\n" + (result.stderr or "").strip()[-2000:]
        raise SmokeError(f"Command failed ({result.returncode}): {' '.join(map(str, argv))}\n{detail}")
    return result.stdout.strip()


def _json(stdout):
    try:
        return json.loads(stdout)
    except json.JSONDecodeError as error:
        raise SmokeError(f"Expected JSON output, got: {stdout[:500]}") from error


def _create_venv(venv):
    uv = shutil.which("uv")
    if uv:
        _run([uv, "venv", "--python", sys.executable, venv], cwd=venv.parent)
        return uv
    _run([sys.executable, "-m", "venv", venv], cwd=venv.parent)
    return None


def _install_wheel(uv, python, wheel):
    requirement = f"{Path(wheel).resolve().as_posix()}[clients]"
    if uv:
        _run([uv, "pip", "install", "--python", python, requirement], cwd=python.parent)
        return
    _run([python, "-m", "pip", "install", "--disable-pip-version-check", requirement],
         cwd=python.parent)


def _isolated_env(root):
    """Environment for the installed CLI: temporary home, config and state only."""
    drop = {"PYTHONPATH", "VANGUARD_CONFIG", "VANGUARD_HOME", "VANGUARD_INSTALL",
            "CODEX_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME"}
    env = {key: value for key, value in os.environ.items() if key.upper() not in drop}
    home = root / "дом-пользователя"
    xdg = root / "конфиг-клиента"
    env.update({
        "HOME": str(home),
        "USERPROFILE": str(home),
        "XDG_CONFIG_HOME": str(xdg),
        "XDG_DATA_HOME": str(xdg / "data"),
        "APPDATA": str(home / "AppData" / "Roaming"),
        "LOCALAPPDATA": str(home / "AppData" / "Local"),
        "VANGUARD_HOME": str(root / "данные-пользователя"),
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
    })
    return env


def _fake_opencode(root):
    bindir = root / "программы"
    bindir.mkdir(parents=True, exist_ok=True)
    executable = bindir / ("opencode.exe" if os.name == "nt" else "opencode")
    executable.write_text("", encoding="utf-8")
    if os.name != "nt":
        executable.chmod(0o755)
    return bindir


def smoke(wheel, *, temp_root=None, keep=False, python=None, timeout=180):
    """Run the clean-install smoke test and return a JSON-ready report."""
    wheel = Path(wheel).expanduser().resolve()
    if not wheel.is_file():
        raise SmokeError(f"Wheel not found: {wheel}")
    version = wheel_version(wheel)
    work = Path(temp_root).expanduser().resolve() if temp_root else None
    if work is None:
        work = Path(tempfile.mkdtemp(prefix="vanguard-тест-"))
    elif work.exists():
        raise SmokeError(f"Temporary root already exists: {work}")
    work.mkdir(parents=True, exist_ok=True)
    steps = []
    try:
        venv = work / "venv-тест"
        uv = _create_venv(venv)
        python = _venv_python(venv) if python is None else Path(python)
        if not python.is_file():
            raise SmokeError(f"Python not found after venv creation: {python}")
        _install_wheel(uv, python, wheel)
        steps.append("installed")

        env = _isolated_env(work)
        bindir = _fake_opencode(work)
        env["PATH"] = str(bindir) + os.pathsep + env.get("PATH", "")
        project = work / "проект"
        project.mkdir()

        result = _run([python, "-m", "vanguard", "--version"], cwd=project, env=env, timeout=timeout)
        expected = f"vanguard-harness {version}"
        if result != expected:
            raise SmokeError(f"--version returned {result!r}, expected {expected!r}")
        steps.append("version")

        _run([python, "-m", "vanguard", "init", "--force"], cwd=project, env=env, timeout=timeout)
        config = Path(env["VANGUARD_HOME"]) / "harness.toml"
        if not config.is_file():
            raise SmokeError(f"init did not write the user config: {config}")
        steps.append("init")

        described = _json(_run([python, "-m", "vanguard", "paths"], cwd=project, env=env,
                               timeout=timeout))
        package = Path(described["package"]).resolve()
        if venv.resolve() not in package.parents:
            raise SmokeError(f"paths reports a package outside the clean venv: {package}")
        skills = described.get("skills", {}).get("available", [])
        if not {"vanguard-orchestrator", "vanguard-build", "vg"}.issubset(skills):
            raise SmokeError(f"Packaged skills are missing: {skills}")
        steps.append("paths")

        plan = project / "plan.json"
        plan.write_text(json.dumps({
            "version": 1, "name": "Smoke plan", "spec": "Validate a static plan without running it.",
            "risk_review": {"risk": "low", "human_gate_required": False},
            "tasks": [{"id": "hello", "title": "Hello", "prompt": "No work.",
                       "paths": ["hello.txt"],
                       "checks": [["{python}", "-m", "pytest", "-q"]]}],
            "integration_checks": [["{python}", "-m", "pytest", "-q"]],
        }), encoding="utf-8")
        validated = _json(_run([python, "-m", "vanguard", "validate", plan], cwd=project,
                               env=env, timeout=timeout))
        if validated.get("valid") is not True:
            raise SmokeError(f"validate failed: {validated}")
        steps.append("validate")

        _run([python, "-m", "vanguard", "doctor"], cwd=project, env=env, timeout=timeout)
        steps.append("doctor")

        connected = _json(_run([python, "-m", "vanguard", "connect", "opencode"], cwd=project,
                               env=env, timeout=timeout))
        if not connected.get("skill_installed"):
            raise SmokeError(f"connect did not install the orchestrator skill: {connected}")
        if not (Path(env["USERPROFILE"]) / ".agents" / "skills" / "vg" / "SKILL.md").is_file():
            raise SmokeError("connect did not install the vg alias")
        steps.append("connect")

        checked = _json(_run([python, "-m", "vanguard", "connect", "check", "opencode"],
                             cwd=project, env=env, timeout=timeout))
        if checked.get("handshake") != "passed":
            raise SmokeError(f"MCP handshake did not pass: {checked}")
        if checked.get("version_match") is not True or checked.get("server_version") != version:
            raise SmokeError(f"MCP version mismatch: {checked}")
        steps.append("mcp-handshake")

        state = Path(described["state"])
        if state.exists():
            raise SmokeError(f"Read-only smoke commands created state: {state}")
        report = {"ok": True, "version": version, "wheel": str(wheel), "temp_root": str(work),
                  "steps": steps}
    except Exception:
        if keep:
            print(f"smoke temp directory kept: {work}", file=sys.stderr)
        else:
            shutil.rmtree(work, ignore_errors=True)
        raise
    if not keep:
        shutil.rmtree(work, ignore_errors=True)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", required=True)
    parser.add_argument("--temp-root")
    parser.add_argument("--keep", action="store_true", help="Keep the temporary venv after the run")
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args(argv)
    try:
        report = smoke(args.wheel, temp_root=args.temp_root, keep=args.keep, timeout=args.timeout)
    except SmokeError as error:
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=True, indent=2))
        return 1
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
