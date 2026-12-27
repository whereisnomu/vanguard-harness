"""A disposable two-task RED/GREEN example. Offline fixtures are labelled explicitly."""
import argparse
import json
import uuid
from pathlib import Path

from vanguard.budget import request_stop
from vanguard.cli import config, worker_for
from vanguard.process import git
from vanguard.runner import Orchestrator, save_json

ROOT = Path(__file__).resolve().parents[1]
SUBTOTAL = '''def subtotal(items):
    total = 0
    for price_cents, quantity in items:
        if price_cents < 0 or quantity < 0:
            raise ValueError("negative price or quantity")
        total += price_cents * quantity
    return total
'''
RECEIPT = '''from shop import subtotal

def receipt(items):
    return f"Total: {subtotal(items)} cents"
'''


def fixture_worker(task, directory, context):
    if task["id"] == "subtotal":
        (directory / "shop.py").write_text(SUBTOTAL, encoding="utf-8")
    elif task["id"] == "receipt":
        (directory / "receipt.py").write_text(RECEIPT, encoding="utf-8")
    return {"summary": "Deterministic fixture, no model invoked", "backend": "fixture"}


def report(runner, state, backend):
    result = {"status": state["status"], "backend": backend,
              "project": str(runner.repo), "integration": state["integration_path"],
              "run_dir": str(runner.root), "branch": state["integration_branch"],
              "tasks": {k: v["status"] for k, v in state["tasks"].items()}}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if state["status"] == "complete" else 75 if state["status"] == "paused" else 1


def resume_fixture(run_dir):
    run_dir = Path(run_dir).resolve()
    if run_dir.parent != (ROOT / ".vanguard/runs").resolve() or not run_dir.name.startswith("demo-"):
        raise ValueError("Resume requires a demo run directory from this checkout")
    marker = run_dir / "fixture-demo.json"
    if not marker.is_file() or json.loads(marker.read_text(encoding="utf-8")) != {"backend": "fixture"}:
        raise ValueError("Resume requires a fixture demo run")
    state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
    if state["status"] != "paused":
        raise ValueError("Only a paused fixture demo can be resumed")
    repo = Path(state["repo"]).resolve()
    if repo != (ROOT / ".vanguard/demo" / run_dir.name.removeprefix("demo-") / "project").resolve():
        raise ValueError("Demo repository does not match the run")
    plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8"))
    runner = Orchestrator(repo, plan, run_dir, worker=fixture_worker, resume=True,
                          skills_root=ROOT / ".agents/skills")
    return report(runner, runner.execute(), "fixture (NO AI)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", help="Use a real configured worker instead of deterministic fixtures")
    parser.add_argument("--model", help="Override model id for a real API/agent run")
    parser.add_argument("--max-turns", type=int)
    parser.add_argument("--max-sessions", type=int)
    parser.add_argument("--context-tokens", type=int)
    parser.add_argument("--pause-after-first", action="store_true", help="Pause the fixture after the first merge")
    parser.add_argument("--resume", metavar="RUN_DIR", help="Resume a paused fixture demo")
    args = parser.parse_args()
    if (args.pause_after_first or args.resume) and any(
        (args.profile, args.model, args.max_turns, args.max_sessions, args.context_tokens)
    ):
        parser.error("Pause/resume demonstration uses the fixture without model options")
    if args.resume:
        if args.pause_after_first:
            parser.error("Choose either --resume or --pause-after-first")
        return resume_fixture(args.resume)
    root = ROOT / ".vanguard/demo" / uuid.uuid4().hex[:10]
    repo = root / "project"
    repo.mkdir(parents=True)
    files = {"README.md": "Disposable Vanguard demo. Integer cents, no external dependencies.\n",
             ".gitignore": "__pycache__/\n*.pyc\n",
             "shop.py": "def subtotal(items):\n    raise NotImplementedError('subtotal')\n",
             "receipt.py": "def receipt(items):\n    raise NotImplementedError('receipt')\n",
             "tests/__init__.py": "",
             "tests/test_subtotal.py": '''import unittest
from shop import subtotal

class SubtotalTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(subtotal([]), 0)
    def test_two_lines(self):
        self.assertEqual(subtotal([(300, 2), (500, 1)]), 1100)
    def test_negative_quantity(self):
        with self.assertRaises(ValueError):
            subtotal([(300, -1)])
''', "tests/test_receipt.py": '''import unittest
from receipt import receipt

class ReceiptTests(unittest.TestCase):
    def test_receipt(self):
        self.assertEqual(receipt([(300, 2), (500, 1)]), 'Total: 1100 cents')
'''}
    for name, text in files.items():
        p = repo / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    git(repo, "init", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=Vanguard Demo", "-c", "user.email=demo@localhost", "commit", "-m", "test: acceptance cases (RED)")
    plan = {"version": 1, "name": "Shop receipt", "spec": (
        "Public seams: shop.subtotal(items) and receipt.receipt(items). Tests at these two seams are supplied. "
        "Use integer cents. subtotal([])=0; subtotal([(300,2),(500,1)])=1100. Negative values raise ValueError. "
        "receipt returns 'Total: 1100 cents' for those two lines. Preserve tests and public signatures. "
        "Do not add external dependencies."), "tasks": [
        {"id": "subtotal", "title": "Calculate order subtotal", "prompt": "Implement shop.subtotal from the spec.",
         "depends_on": [], "paths": ["shop.py"], "checks": [["{python}", "-m", "unittest", "tests.test_subtotal"]],
         "red": {"check": 0, "contains": "NotImplementedError"}},
        {"id": "receipt", "title": "Render receipt using subtotal", "prompt": "Implement receipt.receipt using shop.subtotal.",
         "depends_on": ["subtotal"], "paths": ["receipt.py"],
         "checks": [["{python}", "-m", "unittest", "tests.test_receipt"]],
         "red": {"check": 0, "contains": "NotImplementedError"}}],
        "integration_checks": [["{python}", "-m", "unittest", "discover", "-s", "tests", "-v"]]}
    save_json(root / "plan.json", plan)
    cfg, base = config(argparse.Namespace(config=None))
    selected = dict(cfg["profiles"][args.profile]) if args.profile else {}
    if args.model:
        selected["model"] = args.model
    worker = worker_for(selected, cfg, base, args.max_turns, args.max_sessions,
                        args.context_tokens) if args.profile else fixture_worker
    continuation = dict(cfg.get("continuation", {}))
    if args.max_sessions is not None:
        continuation["max_sessions"] = args.max_sessions
    if args.context_tokens is not None:
        continuation["context_tokens"] = args.context_tokens
    runtime = {"selected": selected, "routes": {r: selected for r in ("implementer", "reviewer", "researcher")},
               "continuation": continuation} if args.profile else None
    def on_event(event, fields):
        print(event, fields.get("task", ""), fields.get("session", ""), flush=True)
        if args.pause_after_first and event == "task_merged" and fields.get("task") == "subtotal":
            request_stop(runner.root)

    runner = Orchestrator(repo, plan, ROOT / ".vanguard/runs" / ("demo-" + root.name),
                          worker=worker, max_workers=2, skills_root=ROOT / ".agents/skills", runtime=runtime,
                          on_event=on_event)
    if args.pause_after_first:
        runner.root.mkdir(parents=True, exist_ok=True)
        (runner.root / "fixture-demo.json").write_text('{"backend": "fixture"}\n', encoding="utf-8")
    state = runner.execute()
    return report(runner, state, args.profile or "fixture (NO AI)")


if __name__ == "__main__":
    raise SystemExit(main())
