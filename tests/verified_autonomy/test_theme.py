"""Run UI-01 with VANGUARD_TEST_BROWSER=msedge and the fast browser's NODE_PATH."""

import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

import pytest

from test_controller_outcomes import _plan, _repo
from vanguard.app_runtime import AppRuntime
from vanguard.outcomes import OutcomeStore
from vanguard.runner import Orchestrator

HERE = Path(__file__).parent.resolve()


@pytest.mark.parametrize("transport", ["http-fixture", pytest.param("browser", marks=pytest.mark.skipif(
    os.getenv("VANGUARD_TEST_BROWSER") not in ("chrome", "msedge"),
    reason="requires explicit local browser opt-in",
))])
def test_restart_returns_reset_to_worker_and_rechecks_fixed_revision(tmp_path, transport):
    plan = _plan(["{python}", "-B", "-c",
                  "from theme_site import initial_theme; assert initial_theme(None) == 'light'"])
    task = plan["tasks"][0]
    task.update(paths=["theme_site.py"], requires=["local_browser"],
                outcomes=[dict(id="theme", criterion="dark", required=True)],
                verification=[dict(outcome_id="theme", check_index=0)])
    feedback = []

    def worker(task, directory, context):
        feedback.append(context.get("verification_feedback"))
        source = (HERE / "theme_site.py").read_text(encoding="utf-8")
        if len(feedback) == 1:
            source = source.replace('sys.argv[3] == "fixed"', "False")
        (directory / "theme_site.py").write_text(source, encoding="utf-8")
        return {"verdict": "pass"}

    def observe(directory, **binding):
        store = tmp_path / f"theme-{len(feedback)}-{directory.name}"
        for phase in ("save", "restart"):
            app = AppRuntime([sys.executable, "-B", "theme_site.py", "{port}", str(store), "fixed"],
                             cwd=directory).start()
            try:
                if transport == "browser":
                    value = subprocess.check_output(
                        ["node", str(HERE / "theme_probe.cjs"), app.origin, phase],
                        text=True, timeout=50, cwd=HERE,
                    ).strip()
                else:
                    # Deterministic controller double for CI without a browser.
                    body = b"theme=dark" if phase == "save" else None
                    with build_opener(ProxyHandler({})).open(app.origin + "/", body, timeout=5) as response:
                        value = response.read().decode().split("Current theme: ")[1].split("<")[0]
                if phase == "save":
                    assert value == store.read_text(encoding="utf-8") == "dark"
            finally:
                app.stop()
        return dict(binding, observed=value, verdict="pass" if value == "dark" else "fail")

    root = tmp_path / "run"
    result = Orchestrator(
        _repo(tmp_path / "repo"), plan, root, worker=worker, browser_observer=observe,
        worker_routes={"implementer": {"backend": "codex", "local_browser": True,
                                        "verified_repair_attempts": 1}},
    ).execute()
    rows = OutcomeStore(root, result["run_id"]).read("verify", 1)["outcomes"]
    assert result["status"] == "complete", (result["tasks"], rows)
    assert "observed light" in json.dumps(feedback[1])
    assert [r["verdict"] for r in rows] == ["fail", "pass", "pass"]
    assert rows[0]["revision"] != rows[1]["revision"]
