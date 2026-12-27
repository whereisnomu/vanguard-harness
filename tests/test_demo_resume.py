import importlib.util
import json
import sys
from pathlib import Path

import pytest


def load_demo():
    path = Path(__file__).resolve().parents[1] / "tools/demo.py"
    spec = importlib.util.spec_from_file_location("vanguard_demo", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_fixture_pauses_and_resumes_saved_run(tmp_path, monkeypatch):
    demo = load_demo()
    monkeypatch.setattr(demo, "ROOT", tmp_path)
    monkeypatch.setattr(demo, "config", lambda _: ({"profiles": {}}, tmp_path))
    monkeypatch.setattr(sys, "argv", ["demo.py", "--pause-after-first"])
    assert demo.main() == 75
    run = next((tmp_path / ".vanguard/runs").glob("demo-*"))
    paused = json.loads((run / "state.json").read_text(encoding="utf-8"))
    assert paused["status"] == "paused"
    assert paused["tasks"]["subtotal"]["status"] == "merged"
    assert paused["tasks"]["receipt"]["status"] == "pending"

    monkeypatch.setattr(sys, "argv", ["demo.py", "--resume", str(run)])
    assert demo.main() == 0
    complete = json.loads((run / "state.json").read_text(encoding="utf-8"))
    assert complete["status"] == "complete"
    assert all(task["status"] == "merged" for task in complete["tasks"].values())
    with pytest.raises(ValueError, match="Only a paused"):
        demo.resume_fixture(run)


def test_resume_rejects_non_fixture_runs(tmp_path, monkeypatch):
    demo = load_demo()
    monkeypatch.setattr(demo, "ROOT", tmp_path)
    run = tmp_path / ".vanguard/runs/demo-other"
    run.mkdir(parents=True)
    with pytest.raises(ValueError, match="fixture demo"):
        demo.resume_fixture(run)
