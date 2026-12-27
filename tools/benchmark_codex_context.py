"""Compare full and scoped XML on synthetic Codex tasks. Model calls are opt-in."""

import argparse
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from vanguard.xml_context import worker_xml


def fixture(count, padding):
    """Create independent tasks with a shared requirement and a dependency."""
    spec = "# Global\nThe global value is stable.\n# Foundation {#BASE}\nThe dependency value is shared.\n"
    tasks = [{"id": f"task-{i}", "prompt": "Report the values for this task."} for i in range(count)]
    rules = {"BASE": {"tasks": ["foundation"]}}
    for i, task in enumerate(tasks):
        key = f"REQ-{i}"
        spec += f"# Slice {i} {{#{key}}}\nThe value is value-{i}.\n"
        spec += "Background detail for this slice.\n" * padding
        rules[key] = {"tasks": [task["id"]], "depends_on": ["BASE"]}
    context = {"spec": spec}
    scoped = {**context, "spec_routing": {"version": 1, "sections": rules},
              "spec_path": "specification.md", "task_ids": ["foundation", *(t["id"] for t in tasks)]}
    return tasks, context, scoped


def prompt_for(task, context):
    return ("Read only the supplied XML. Return a JSON object with exactly three string fields "
            "named global, value, and dependency, using the values specified for this task. "
            "Do not use tools or read files.\n" + worker_xml(task, context))


def run_codex(executable, cwd, prompt, model=None, timeout=300):
    """Read usage from Codex JSON events without retaining terminal transcripts."""
    output = Path(cwd) / "last-message.txt"
    argv = [executable, "exec", "--ignore-user-config", "--ephemeral", "--sandbox", "read-only",
            "--skip-git-repo-check", "--no-subagents", "--no-read-memories", "--web-search", "disabled",
            "--json", "--output-last-message", str(output)]
    if model:
        argv.extend(["--model", model])
    argv.append("-")
    start = time.perf_counter()
    result = subprocess.run(argv, cwd=cwd, input=prompt, text=True, encoding="utf-8",
                            capture_output=True, timeout=timeout, check=False)
    elapsed = time.perf_counter() - start
    if result.returncode or not output.is_file():
        raise RuntimeError(f"Codex failed with exit code {result.returncode}")
    usage = []
    for line in result.stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("type") == "turn.completed" and isinstance(event.get("usage"), dict):
            usage.append(event["usage"])
    try:
        answer = json.loads(output.read_text(encoding="utf-8"))
    except (ValueError, UnicodeError):
        answer = None
    finally:
        output.unlink()
    keys = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")
    totals = {key: sum(row[key] for row in usage) if usage and all(type(row.get(key)) is int for row in usage)
              else None for key in keys}
    return {"answer": answer, "seconds": round(elapsed, 3), "usage": totals}


def compare(count, padding, repeat, invoke):
    tasks, full, scoped = fixture(count, padding)
    results = []
    for repetition in range(repeat):
        for i, task in enumerate(tasks):
            expected = {"global": "stable", "value": f"value-{i}", "dependency": "shared"}
            modes = (("full", full), ("scoped", scoped))
            for mode, context in modes if (repetition + i) % 2 == 0 else reversed(modes):
                prompt = prompt_for(task, context)
                observation = invoke(prompt)
                results.append({"task": task["id"], "repeat": repetition, "mode": mode,
                                "input_bytes": len(prompt.encode("utf-8")),
                                "correct": observation["answer"] == expected,
                                "seconds": observation["seconds"], "usage": observation["usage"]})
    return {"schema_version": 1, "synthetic": True, "observations": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", action="store_true", help="Run Codex and consume your configured Codex quota")
    parser.add_argument("--executable", default="codex")
    parser.add_argument("--model")
    parser.add_argument("--tasks", type=int, default=3)
    parser.add_argument("--padding", type=int, default=50)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    if not (1 <= args.tasks <= 8 and 0 <= args.padding <= 300 and 1 <= args.repeat <= 5 and args.timeout > 0):
        parser.error("Use 1..8 tasks, 0..300 padding lines, 1..5 repeats and a positive timeout")
    if not args.codex:
        tasks, full, scoped = fixture(args.tasks, args.padding)
        print(json.dumps({"dry_run": True, "calls_if_enabled": len(tasks) * args.repeat * 2,
                          "full_bytes": len(prompt_for(tasks[0], full).encode()),
                          "scoped_bytes": len(prompt_for(tasks[0], scoped).encode())}, indent=2))
        return
    executable = shutil.which(args.executable)
    if not executable:
        parser.error("Codex executable not found")
    with tempfile.TemporaryDirectory(prefix="vanguard-codex-benchmark-") as cwd:
        result = compare(args.tasks, args.padding, args.repeat,
                         lambda prompt: run_codex(executable, cwd, prompt, args.model, args.timeout))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
