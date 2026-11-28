"""Install and diagnose the Vanguard browser integration from its own checkout."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def executable(name, windows_suffix):
    command = shutil.which(name + windows_suffix if os.name == "nt" else name)
    if command is None:
        raise ValueError(f"Install {name} and make it available on PATH.")
    return command


def check_node():
    node = executable("node", ".exe")
    result = subprocess.run(
        [node, "--version"], capture_output=True, text=True, timeout=10, check=True
    )
    major = result.stdout.strip().removeprefix("v").split(".", 1)[0]
    if not major.isdecimal() or int(major) < 20:
        raise ValueError("Fast browser requires Node.js 20 or newer.")
    return node


def setup(integration):
    npm = executable("npm", ".cmd")
    if not (integration / "package-lock.json").is_file():
        raise ValueError("Missing fast browser package-lock.json. Use a complete Vanguard checkout.")

    local_tools = ROOT / ".tools"
    local_tools.mkdir(exist_ok=True)
    env = {key: value for key, value in os.environ.items() if not key.lower().startswith("npm_config_")}
    with tempfile.TemporaryDirectory(prefix="fast-browser-npm-", dir=local_tools) as configs:
        userconfig = Path(configs) / "user.npmrc"
        globalconfig = Path(configs) / "global.npmrc"
        userconfig.touch()
        globalconfig.touch()
        env.update(
            NPM_CONFIG_USERCONFIG=str(userconfig),
            NPM_CONFIG_GLOBALCONFIG=str(globalconfig),
            NPM_CONFIG_CACHE=str(local_tools / "fast-browser-npm-cache"),
        )
        result = subprocess.run(
            [npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund"],
            cwd=integration,
            env=env,
            timeout=180,
        )
    if result.returncode:
        raise ValueError("npm ci failed. See npm output above.")
    print("Fast browser dependencies installed. Run doctor from the interactive desktop.")


def doctor(node, integration):
    server = integration / "server.cjs"
    lockfile = integration / "package-lock.json"
    if not server.is_file() or not lockfile.is_file():
        raise ValueError("Browser server or lockfile missing. Use a complete Vanguard checkout.")
    package = integration / "node_modules" / "playwright-core" / "package.json"
    if not package.is_file():
        raise ValueError("playwright-core is missing. Run tools/fast-browser-setup.py setup first.")
    lock = json.loads(lockfile.read_text(encoding="utf-8"))
    pinned = lock.get("packages", {}).get("node_modules/playwright-core", {}).get("version")
    installed = json.loads(package.read_text(encoding="utf-8")).get("version")
    if not pinned or installed != pinned:
        raise ValueError("playwright-core differs from the lockfile. Run tools/fast-browser-setup.py setup.")

    frames = [
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/call", "params": {
            "name": "browser_batch", "arguments": {"actions": [{"action": "inspect"}]},
        }},
    ]
    request = "".join(json.dumps({"jsonrpc": "2.0", **frame}) + "\n" for frame in frames)
    try:
        result = subprocess.run(
            [node, str(server)], cwd=integration, input=request, capture_output=True,
            encoding="utf-8", timeout=25,
        )
    except subprocess.TimeoutExpired:
        raise ValueError("Headed Edge probe timed out. Run doctor from the interactive desktop.") from None
    if result.returncode:
        raise ValueError(result.stderr.strip() or "Browser server exited before completing the probe.")
    try:
        responses = {frame.get("id"): frame for frame in map(json.loads, result.stdout.splitlines())}
        reply = responses[2]
        if "error" in reply:
            raise ValueError(reply["error"]["message"])
        probe = reply["result"]
        batch = json.loads(probe["content"][0]["text"])
    except (AttributeError, IndexError, KeyError, TypeError, json.JSONDecodeError):
        raise ValueError("Browser server returned an invalid MCP probe response.") from None
    if probe.get("isError") or batch.get("error"):
        raise ValueError(batch.get("error") or "The browser inspection failed.")
    if not isinstance(batch.get("snapshot"), str):
        raise ValueError("Browser inspection returned no accessibility snapshot.")
    print(f"Headed Edge is ready (playwright-core {installed}).")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("setup", "doctor"))
    args = parser.parse_args(argv)
    integration = ROOT / "integrations" / "fast-browser"
    try:
        node = check_node()
        if args.command == "setup":
            setup(integration)
        else:
            doctor(node, integration)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Fast browser {args.command} failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
