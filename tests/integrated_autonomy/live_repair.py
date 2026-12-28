"""Opt-in paired local-model repair experiment. Never uses the desktop or a remote API."""

import argparse
import hashlib
import io
import itertools
import json
import os
import subprocess
import sys
import tarfile
import time
import zipfile
from pathlib import Path

ARCHIVE = Path(__file__).parent / "results" / "paired-acceptance.zip"
ARCHIVE_HASH = "eb1d726583ffd41478afb6e9d254ee7cf1d1fe3fc2d04921a9f77789b19e3fc3"
ORACLE = Path(__file__).with_name("oracle.py").resolve()
MODEL = "vanguard-review-omnicoder"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def save(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=True,
                          timeout=30).stdout


def check(command, directory):
    result = subprocess.run(command, cwd=directory, capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=30)
    return {"code": result.returncode, "output": result.stdout[-500:]}


def unpack_source(data, destination, revision):
    destination.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        if archive.pax_headers.get("comment") != revision:
            raise ValueError("Source revision mismatch")
        for member in archive:
            path = destination / member.name
            if (not path.resolve().is_relative_to(destination.resolve())
                    or not (member.name.startswith("src/") or (member.name == "src" and member.isdir()))):
                raise ValueError("Unsafe source archive")
            if member.isdir():
                path.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(archive.extractfile(member).read())
            else:
                raise ValueError("Unsupported source archive entry")


def case(directory, source, kind, seed):
    # Imports must resolve to the frozen revision selected by the parent process.
    from vanguard import agents
    from vanguard.runner import Orchestrator

    if not Path(agents.__file__).resolve().is_relative_to(source.resolve()):
        raise ValueError("Wrong Vanguard revision")
    repo = directory / "project"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    if kind == "vanguard":
        original = (source / "vanguard" / "run_budget.py").read_text(encoding="utf-8")
        needle = "return self._remaining\n"
        if original.count(needle) != 1:
            raise ValueError("Budget mutation unavailable")
        package = repo / "src" / "vanguard"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("", encoding="utf-8")
        (package / "run_budget.py").write_text(original.replace(needle, "return self._remaining + 1\n"),
                                               encoding="utf-8")
        (repo / "exercise.py").write_text(
            "import sys\nfrom pathlib import Path\nsys.path.insert(0, str(Path.cwd() / 'src'))\n"
            "from vanguard.run_budget import RunBudget\ndef answer():\n"
            "    ticks = iter([0, 7])\n"
            "    return RunBudget.start(10, wall_time=100, monotonic=lambda: next(ticks)).remaining()\n",
            encoding="utf-8")
        path = "src/vanguard/run_budget.py"
        prompt = "Fix the remaining() budget calculation in src/vanguard/run_budget.py. Change only that file."
    else:
        (repo / "exercise.py").write_text("def answer():\n    return 4\n", encoding="utf-8")
        path = "exercise.py"
        prompt = "Fix exercise.py so answer() returns 3. Change only that file."
    git(repo, "add", ".")
    git(repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@localhost",
        "commit", "-m", "initial")
    command = [sys.executable, "-B", str(ORACLE), str(source)]
    initial = check(command, repo)
    if initial["code"] == 0:
        raise ValueError("The injected defect was not observed")
    plan = {"version": 1, "name": "Local repair comparison", "spec": "answer() returns 3.",
            "tasks": [{"id": "answer", "title": "Repair answer", "prompt": prompt,
                       "paths": [path], "depends_on": [], "checks": [command]}],
            "integration_checks": [command]}
    client = agents.ChatClient(model=MODEL, local_only=True, key_env="", timeout=90,
                               max_tokens=1024, seed=seed)
    if client.loaded_context() != 32768:
        raise ValueError("Load the selected local model with a 32768-token context")
    worker = agents.LocalWorker(client, max_turns=12, max_sessions=1, context_tokens=32768)
    started = time.monotonic()
    try:
        result = Orchestrator(repo, plan, directory / "run", worker=worker, timeout=60,
                              budget_settings={"max_seconds": 300, "max_steps": 40},
                              evidence_class="live-route").execute()
        integration = Path(result["integration_path"])
        final = check(command, integration) if (integration / "exercise.py").is_file() else None
        status = result["status"]
        error = result.get("tasks", {}).get("answer", {}).get("error")
    except Exception as exc:
        status, final, error = "error", None, type(exc).__name__ + ": " + str(exc)[:500]
    trace = directory / "run" / "evidence" / "agent-answer-1.json"
    usage = json.loads(trace.read_text(encoding="utf-8")).get("usage_by_call", []) if trace.exists() else []
    return {"status": status, "initial": initial, "final": final, "error": error,
            "model": MODEL, "seed": seed, "model_calls": client.calls,
            "prompt_tokens": sum(r.get("prompt_tokens", 0) for r in usage),
            "completion_tokens": sum(r.get("completion_tokens", 0) for r in usage),
            "seconds": time.monotonic() - started, "cost_usd": None}


def run(output):
    output = output.resolve()
    if output.is_relative_to(Path(__file__).resolve().parents[2]):
        raise ValueError("Output must be outside the repository")
    output.mkdir(parents=True, exist_ok=True)
    if sha(ARCHIVE.read_bytes()) != ARCHIVE_HASH:
        raise ValueError("Frozen comparison archive changed")
    with zipfile.ZipFile(ARCHIVE) as archive:
        frozen = json.loads(archive.read("manifest.json"))
        manifest = {"model": MODEL, "backend": "LM Studio loopback", "archive": ARCHIVE_HASH,
                    "revisions": frozen["revisions"], "seeds": [7, 8, 9],
                    "projects": ["vanguard", "separate"], "scope": "repair only",
                    "limits": {"turns": 12, "seconds": 300, "steps": 40, "context": 32768},
                    "scripts": {p.name: sha(p.read_bytes()) for p in (Path(__file__), ORACLE)}}
        existing = output / "manifest.json"
        if existing.exists() and json.loads(existing.read_text(encoding="utf-8")) != manifest:
            raise ValueError("Existing experiment has a different manifest")
        save(existing, manifest)
        for arm in ("baseline", "candidate"):
            source = output / ("source-" + arm)
            data = archive.read(f"controller/{arm}.tar")
            if sha(data) != frozen["archives"][arm]:
                raise ValueError("Source archive hash mismatch")
            if not source.exists():
                unpack_source(data, source, frozen["revisions"][arm])
        for kind, seed in itertools.product(manifest["projects"], manifest["seeds"]):
            # Alternate order to reduce systematic warm-up effects.
            arms = ("baseline", "candidate") if seed % 2 else ("candidate", "baseline")
            for arm in arms:
                name = f"{arm}-{kind}-{seed}"
                directory = output / name
                observation = directory / "observation.json"
                if observation.exists():
                    continue
                if directory.exists():
                    raise ValueError(f"Incomplete case needs inspection: {directory}")
                directory.mkdir()
                source = output / ("source-" + arm) / "src"
                env = dict(os.environ, PYTHONPATH=str(source), PYTHONDONTWRITEBYTECODE="1")
                try:
                    result = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()),
                                             "--case", str(directory), str(source), kind, str(seed)],
                                            env=env, capture_output=True, text=True, encoding="utf-8",
                                            errors="replace", timeout=360, check=True)
                    record = json.loads(result.stdout.splitlines()[-1])
                except (subprocess.SubprocessError, ValueError, IndexError) as error:
                    record = {"status": "error", "error": type(error).__name__, "cost_usd": None}
                record.update(arm=arm, project=kind, revision=frozen["revisions"][arm])
                save(observation, record)
                print(name, record["status"], flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--case":
        directory, source, kind, seed = sys.argv[2:]
        print(json.dumps(case(Path(directory), Path(source), kind, int(seed))))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--allow-local-model", action="store_true", required=True)
        parser.add_argument("--output", type=Path, required=True)
        run(parser.parse_args().output)
