"""Real Edge and axe against an ephemeral, loopback-only fixture."""

import os
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from vanguard.webqa import execute, render_report, validate_manifest

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "integrations/webqa"
EDGE = Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"
READY = shutil.which("node") and (RUNTIME / "node_modules/playwright-core/package.json").is_file() and (
    EDGE.is_file() or shutil.which("microsoft-edge") or shutil.which("msedge")
)

HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Local QA fixture</title><style>body { color: #111; background: #fff; }</style></head>
<body><main><h1>Practice</h1><button id="start" onclick="this.hidden=true; document.getElementById('done').hidden=false">
Start</button><p id="done" role="status" hidden>Ready</p></main></body></html>"""


class Fixture(BaseHTTPRequestHandler):
    def do_GET(self):
        body = HTML if self.path != "/overflow" else HTML.replace("</style>", "main { width: 2000px; }</style>")
        if self.path == "/bad":
            body = HTML.replace("<main>", '<main><button></button><img src="http://example.invalid/image" alt="">')
        encoded = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, *_):
        pass


@pytest.fixture
def origin():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.mark.skipif(not READY, reason="Node, local webqa dependencies and Microsoft Edge required")
def test_real_browser_keyboard_and_responsive_checks(origin):
    manifest = validate_manifest({
        "version": 1, "origin": origin, "viewports": [{"width": 320, "height": 720}, {"width": 1280, "height": 800}],
        "allow_interactions": True, "steps": [
        {"action": "press", "key": "Tab"},
        {"action": "focused", "role": "button", "name": "Start"},
        {"action": "press", "key": "Enter"},
        {"action": "hidden", "role": "button", "name": "Start"},
    ]})
    results = execute(manifest, RUNTIME)
    assert len(results) == 2
    for viewport in results:
        statuses = {check["id"]: check["status"] for check in viewport["checks"]}
        assert statuses == {
            "navigation": "pass", "step-1-press": "pass", "step-2-focused": "pass",
            "step-3-press": "pass", "step-4-hidden": "pass", "horizontal-fit": "pass",
            "axe": "pass", "network": "pass",
        }
    assert render_report(results, "json")[1] == 0


@pytest.mark.skipif(not READY, reason="Node, local webqa dependencies and Microsoft Edge required")
def test_real_browser_detects_failure_and_skips_following_steps(origin):
    manifest = validate_manifest({
        "version": 1, "origin": origin, "path": "/overflow",
        "viewports": [{"width": 320, "height": 720}],
        "steps": [{"action": "visible", "role": "heading", "name": "Missing"},
                  {"action": "visible", "role": "heading", "name": "Practice"}],
    })
    results = execute(manifest, RUNTIME)
    statuses = {check["id"]: check["status"] for check in results[0]["checks"]}
    assert statuses["step-1-visible"] == "fail"
    assert statuses["step-2-visible"] == "unknown"
    assert statuses["horizontal-fit"] == "fail"
    assert render_report(results, "json")[1] == 1


@pytest.mark.skipif(not READY, reason="Node, local webqa dependencies and Microsoft Edge required")
def test_real_browser_detects_axe_violation_and_blocked_resource(origin):
    manifest = validate_manifest({
        "version": 1, "origin": origin, "path": "/bad", "viewports": [{"width": 320, "height": 720}],
    })
    checks = {check["id"]: check for check in execute(manifest, RUNTIME)[0]["checks"]}
    assert checks["axe"]["status"] == "fail"
    assert "button-name" in checks["axe"]["rules"]
    assert checks["network"]["status"] == "unknown"
