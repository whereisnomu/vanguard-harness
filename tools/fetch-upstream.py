"""Fetch the pinned official Hermes source with Git partial/sparse checkout."""
import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMIT = "8fc0374447313e276f6b9a2764bfc750190c966a"
TAG = "v0.23.4"
SOURCE = ROOT / ".tools/sources/hermes-release"
PACKAGES = ["agent", "tools", "hermes_cli", "gateway", "tui_gateway", "cron", "acp_adapter",
            "plugins", "providers", "hermes_platform", "hermes_agent", "pm", "persistence",
            "session_rules", "utils", "skills", "locales", "prompts"]


def git(*args):
    return subprocess.check_output(["git", *args], text=True, encoding="utf-8", timeout=600).strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    if not SOURCE.exists():
        if args.verify_only:
            raise SystemExit("Hermes source is absent")
        SOURCE.parent.mkdir(parents=True, exist_ok=True)
        git("clone", "--depth", "1", "--filter=blob:none", "--no-checkout", "--branch", TAG,
            "https://github.com/NousResearch/hermes-agent.git", str(SOURCE))
    if git("-C", str(SOURCE), "rev-parse", "HEAD") != COMMIT:
        raise SystemExit("Source HEAD differs from the pin; inspect before changing it")
    if not args.verify_only:
        git("-C", str(SOURCE), "sparse-checkout", "init", "--cone")
        git("-C", str(SOURCE), "sparse-checkout", "set", *PACKAGES)
        git("-C", str(SOURCE), "checkout", TAG)
    if not (SOURCE / "pyproject.toml").exists():
        raise SystemExit("Source checkout is incomplete")
    print(json.dumps({"repo": "NousResearch/hermes-agent", "tag": TAG, "commit": COMMIT,
                      "source": str(SOURCE), "verified": True}, indent=2))


if __name__ == "__main__":
    main()
