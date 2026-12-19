import functools
import html
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from handwriting_ink_v2.trajectory import import_trajectory

UI = Path(__file__).resolve().parents[1] / "handwriting_ink_v2" / "capture_ui"
NODE = shutil.which("node")
EDGE = shutil.which("msedge")
if not EDGE:
    candidate = Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"
    if candidate.is_file():
        EDGE = str(candidate)

NODE_CHECK = r"""
const assert = require("node:assert/strict");
const { InkSession } = require(process.argv[1]);
const s = new InkSession();
const p = (t, pressure) => s.point(10, 20, t, pressure);
assert.equal(s.down(1, p(1, 0)), false);
s.start();
s.down(1, p(10, 1)); s.cancel(1);
s.down(1, p(100, 0)); s.move(1, p(104.5, .75)); s.up(1, p(110, 0));
s.down(2, p(120, null)); s.cancel(2);
s.down(3, p(140, null)); s.up(3, p(150, null));
s.down(4, p(160, 1)); s.stop();
assert.equal(s.active, null);
assert.equal(s.point(-1, 0, 0, null), null);
assert.equal(s.point(0, 0, 0, 2), null);
const data = s.export();
s.reset(); assert.equal(s.export(), null);
process.stdout.write(JSON.stringify(data));
"""

BROWSER_CHECK = r"""
<script>
try {
  const pad = document.getElementById("pad"), r = pad.getBoundingClientRect();
  // Synthetic PointerEvents do not create an active native pointer.
  pad.setPointerCapture = () => {};
  const ctx = pad.getContext("2d"), clear = ctx.clearRect.bind(ctx);
  let clears = 0;
  ctx.clearRect = (...args) => { clears++; return clear(...args); };
  const click = id => document.getElementById(id).click();
  function send(type, time, pressure, pointerType = "pen") {
    const e = new PointerEvent(type, {pointerId:1, pointerType, pressure, button:0,
      clientX:r.left+r.width/4, clientY:r.top+r.height/2, bubbles:true});
    Object.defineProperty(e, "timeStamp", {value:time});
    pad.dispatchEvent(e);
  }
  click("start");
  send("pointerdown", 100, 0); send("pointermove", 104.5, .75); send("pointerup", 110, 0);
  if (clears !== 0) throw Error("completed stroke triggered full redraw");
  send("pointerdown", 120, 1); send("pointercancel", 125, 0);
  if (clears !== 1) throw Error("cancel did not redraw");
  send("pointerdown", 140, 0, "mouse"); send("pointerup", 150, 0, "mouse");
  click("stop");
  const a = document.createElement.bind(document);
  let exported = null;
  URL.createObjectURL = blob => { exported = blob; return "blob:test"; };
  HTMLAnchorElement.prototype.click = () => {};
  click("export");
  exported.text().then(text => { document.body.textContent = "RESULT" + text + "END"; });
} catch (e) { document.body.textContent = "ERROR" + e.message; }
</script>
"""


class SyntheticPage(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/":
            return super().do_GET()
        page = (UI / "index.html").read_bytes() + BROWSER_CHECK.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(page)

    def log_message(self, *args):
        pass


class CaptureTests(unittest.TestCase):
    @unittest.skipUnless(NODE, "Node.js unavailable")
    def test_capture_limits_discard_only_unfinished_stroke(self):
        script = r"""
const assert = require("node:assert/strict");
const { InkSession } = require(process.argv[1]);
for (const limits of [{points: 3}, {strokes: 1}, {chars: 250}]) {
  const s = new InkSession(limits), p = t => s.point(10, 20, t, 0);
  s.start(); assert(s.down(1, p(1))); assert(s.up(1, p(2)));
  if (s.down(2, p(3))) { s.move(2, p(4)); s.up(2, p(5)); }
  assert(s.limitReached); assert(!s.recording); assert.equal(s.active, null);
  assert.equal(s.export().strokes.length, 1);
  assert(JSON.stringify(s.export()).length <= (limits.chars ?? 32000000));
  s.reset(); assert.equal(s.export(), null); assert(!s.limitReached);
}
"""
        subprocess.run([NODE, "-e", script, str(UI / "capture.js")], check=True, timeout=15)

    @unittest.skipUnless(NODE, "Node.js unavailable")
    def test_session_round_trip(self):
        raw = subprocess.check_output(
            [NODE, "-e", NODE_CHECK, str(UI / "capture.js")], text=True, timeout=15
        )
        strokes = import_trajectory(raw)
        self.assertEqual([[p["t_ms"] for p in s] for s in strokes], [[0, 4.5, 10], [40, 50]])
        self.assertEqual([[p["pressure"] for p in s] for s in strokes], [[0, .75, 0], [None, None]])

    @unittest.skipUnless(EDGE, "Edge unavailable")
    def test_browser_round_trip(self):
        handler = functools.partial(SyntheticPage, directory=str(UI))
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
                    dom = subprocess.check_output([
                        EDGE, "--headless", "--no-first-run", "--disable-background-networking",
                        "--disable-sync", f"--user-data-dir={profile}", "--dump-dom",
                        "--virtual-time-budget=3000", f"http://127.0.0.1:{server.server_port}/",
                    ], timeout=40, encoding="utf-8", stderr=subprocess.DEVNULL)
            finally:
                server.shutdown()
                thread.join()
        self.assertIn("RESULT", dom)
        raw = html.unescape(dom.split("RESULT", 1)[1].split("END", 1)[0])
        strokes = import_trajectory(raw)
        self.assertEqual([[p["t_ms"] for p in s] for s in strokes], [[0, 4.5, 10], [40, 50]])
        self.assertEqual([p["pressure"] for p in strokes[1]], [None, None])
        self.assertAlmostEqual(strokes[0][0]["x"], 300, delta=2)

    def test_import_bounds(self):
        point = {"x": 0, "y": 600, "t_ms": 0}
        session = {"version": 1, "width": 1200, "height": 600, "strokes": [[point]]}
        self.assertIsNone(import_trajectory(json.dumps(session))[0][0]["pressure"])
        for bad in [None, [], {}, session | {"version": True}, session | {"version": 2},
                    session | {"width": 0}, session | {"strokes": []},
                    session | {"strokes": [[]]}, session | {"strokes": [[point], [point | {"t_ms": -1}]]}]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                import_trajectory(json.dumps(bad))
        for change in [{"x": -1}, {"y": 601}, {"pressure": False}, {"pressure": 1.1},
                       {"pressure": -0.1}, {"x": float("nan")}, {"t_ms": 1}, {"x": "1"}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                import_trajectory(json.dumps(session | {"strokes": [[point | change]]}))
        with self.assertRaises(ValueError):
            import_trajectory("{")
