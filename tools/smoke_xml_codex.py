"""Exercise scoped XML handoffs through real Codex workers in a temporary Git repo."""

import argparse
import json
import os
import shutil
import tempfile
from contextlib import nullcontext
from pathlib import Path

from vanguard.agents import CodexWorker
from vanguard.process import git
from vanguard.runner import Orchestrator


def create_fixture(root):
    repo = root / "project"
    repo.mkdir()
    files = {
        "calc.py": "def add(a, b):\n    raise NotImplementedError('add')\n",
        "render.py": "def render(value):\n    raise NotImplementedError('render')\n",
        "tests/__init__.py": "",
        "tests/test_calc.py": ("import unittest\nfrom calc import add\nclass TestCalc(unittest.TestCase):\n"
                               "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n"),
        "tests/test_render.py": ("import unittest\nfrom render import render\nclass TestRender(unittest.TestCase):\n"
                                 "    def test_render(self):\n        self.assertEqual(render(5), 'Total: 5')\n"),
        ".gitignore": "__pycache__/\n*.pyc\n",
    }
    for name, content in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    git(repo, "init", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=Smoke Fixture", "-c", "user.email=fixture@localhost",
        "commit", "-m", "Synthetic baseline")
    return repo


def fixture_plan():
    return {
        "version": 1, "name": "Synthetic XML smoke",
        "spec": ("# Shared\nPreserve supplied tests and public signatures.\n"
                 "# Addition {#ADD}\nImplement calc.add(a,b) as a+b.\n"
                 "# Rendering {#RENDER}\nImplement render.render(value) as 'Total: ' followed by value.\n"),
        "spec_routing": {"version": 1, "sections": {"ADD": {"tasks": ["add"]},
                                                   "RENDER": {"tasks": ["render"], "depends_on": ["ADD"]}}},
        "tasks": [
            {"id": "add", "title": "Implement addition", "prompt": "Implement only calc.add.",
             "paths": ["calc.py"], "checks": [["{python}", "-m", "unittest", "tests.test_calc"]],
             "red": {"check": 0, "contains": "NotImplementedError"}},
            {"id": "render", "title": "Implement rendering", "prompt": "Implement only render.render.",
             "depends_on": ["add"], "paths": ["render.py"],
             "checks": [["{python}", "-m", "unittest", "tests.test_render"]],
             "red": {"check": 0, "contains": "NotImplementedError"}},
        ],
        "integration_checks": [["{python}", "-m", "unittest", "discover", "-s", "tests"]],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", action="store_true", help="Run real Codex workers and consume Codex quota")
    parser.add_argument("--executable", default="codex")
    parser.add_argument("--timeout", type=int, default=180, help="Seconds per Codex worker")
    parser.add_argument("--keep", action="store_true", help="Keep the temporary repository and run evidence")
    args = parser.parse_args()
    if not args.codex or args.timeout < 1:
        parser.error("Pass --codex and a positive timeout to run this live smoke test")
    executable = shutil.which(args.executable)
    if not executable:
        parser.error("Codex executable not found")
    directory = (nullcontext(tempfile.mkdtemp(prefix="vanguard-xml-smoke-")) if args.keep
                 else tempfile.TemporaryDirectory(prefix="vanguard-xml-smoke-"))
    with directory as temp:
        root = Path(temp)
        repo = create_fixture(root)
        worker = CodexWorker(executable, timeout=args.timeout,
                             windows_sandbox="mxc" if os.name == "nt" else None)
        runner = Orchestrator(repo, fixture_plan(), root / "run", worker=worker, max_workers=1, timeout=60)
        state = runner.execute()
        result = {"status": state["status"], "tasks": {k: v["status"] for k, v in state["tasks"].items()},
                  "knowledge": (root / "run/knowledge.xml").is_file()}
        if args.keep:
            result["directory"] = str(root)
        print(json.dumps(result, indent=2))
        return 0 if state["status"] == "complete" and result["knowledge"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
