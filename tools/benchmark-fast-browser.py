"""Compare screenshot-per-action and accessible batch loops on a local form."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import queue
import shutil
import statistics
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, urlsplit


ROOT = Path(__file__).resolve().parents[1]
INTEGRATION = ROOT / "integrations" / "fast-browser"
FORM = ROOT / "tests" / "fixtures" / "fast-browser" / "registration.html"
ACTION_TIMEOUT = 30


def workflows(origin):
    actions = [
        {"action": "navigate", "url": origin},
        {"action": "fill", "label": "Full name (required)", "value": "Ada"},
        {"action": "fill", "placeholder": "Optional note", "value": "Benchmark"},
        {"action": "select", "label": "Track", "value": "design"},
        {"action": "check", "label": "I agree (required)"},
        {"action": "click", "role": "button", "name": "Submit registration"},
        {"action": "wait", "text": "Registration complete"},
    ]
    screenshots = [
        [actions[0], {"action": "screenshot"}],
        [actions[1], {"action": "screenshot"}],
        [actions[2], {"action": "screenshot"}],
        [actions[3], actions[4], {"action": "screenshot"}],
        [actions[5], actions[6], {"action": "screenshot"}],
    ]
    return {"screenshot-sequential": screenshots, "accessible-batch": [actions]}


def summarize(rows):
    result = {}
    for mode in ("screenshot-sequential", "accessible-batch"):
        subset = [row for row in rows if row["mode"] == mode]
        result[mode] = {
            key: round(statistics.median(row[key] for row in subset), 1)
            for key in ("elapsed_ms", "browser_ms", "tool_calls", "screenshots", "accessible_snapshots", "response_bytes")
        }
    baseline = result["screenshot-sequential"]
    batch = result["accessible-batch"]
    result["tool_call_reduction_pct"] = round(
        100 * (1 - batch["tool_calls"] / baseline["tool_calls"]), 1
    )
    result["latency_ratio"] = round(baseline["elapsed_ms"] / max(batch["elapsed_ms"], 0.1), 2)
    return result


class FixtureServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self):
        self.requests = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                server.requests.append(self.path)
                parsed = urlsplit(self.path)
                if parsed.path == "/":
                    body = FORM.read_bytes()
                    status = 200
                elif parsed.path == "/submitted":
                    values = parse_qs(parsed.query)
                    if values.get("name") == ["Ada"] and values.get("track") == ["design"]:
                        body = b"<!doctype html><html><h1>Registration complete</h1></html>"
                        status = 200
                    else:
                        body = b"<!doctype html><html><h1>Registration failed</h1></html>"
                        status = 400
                else:
                    body = b"Not found"
                    status = 404
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, _format, *_args):
                return

        super().__init__(("127.0.0.1", 0), Handler)


class MCPClient:
    def __init__(self, node):
        self.process = subprocess.Popen(
            [node, str(INTEGRATION / "server.cjs")], cwd=INTEGRATION,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", bufsize=1,
        )
        self.lines = queue.Queue()
        self.reader = threading.Thread(target=self._read_lines, daemon=True)
        self.reader.start()
        self.request_id = 0
        self.exchange("initialize", {"protocolVersion": "2024-11-05"})
        self.process.stdin.write(json.dumps({
            "jsonrpc": "2.0", "method": "notifications/initialized",
        }) + "\n")
        self.process.stdin.flush()

    def _read_lines(self):
        for line in self.process.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def exchange(self, method, params):
        self.request_id += 1
        request_id = self.request_id
        request = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
        self.process.stdin.write(json.dumps(request) + "\n")
        self.process.stdin.flush()
        try:
            line = self.lines.get(timeout=ACTION_TIMEOUT)
        except queue.Empty:
            raise TimeoutError(f"MCP {method} timed out") from None
        if line is None:
            raise RuntimeError(f"MCP server exited with code {self.process.poll()}")
        response = json.loads(line)
        if response.get("id") != request_id or "error" in response:
            raise RuntimeError(f"MCP request failed: {response.get('error', response)}")
        return response, len(line.encode("utf-8"))

    def batch(self, actions):
        return self.exchange("tools/call", {
            "name": "browser_batch", "arguments": {"actions": actions},
        })

    def close(self):
        if self.process.stdin and not self.process.stdin.closed:
            self.process.stdin.close()
        try:
            code = self.process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5)
            raise RuntimeError("MCP server did not close its Edge session after EOF") from None
        if code:
            raise RuntimeError(f"MCP server exited with code {code}")


def decode_batch(response):
    result = response.get("result", {})
    if result.get("isError"):
        raise RuntimeError("browser_batch returned an MCP error")
    text = next((item["text"] for item in result.get("content", []) if item.get("type") == "text"), None)
    if text is None:
        raise RuntimeError("browser_batch returned no text result")
    data = json.loads(text)
    if data.get("error") or "failedIndex" in data:
        raise RuntimeError(f"Browser workflow failed: {data}")
    return data, sum(item.get("type") == "image" for item in result.get("content", []))


def run_trial(node, mode):
    fixture = FixtureServer()
    thread = threading.Thread(target=fixture.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{fixture.server_port}/"
    client = None
    try:
        client = MCPClient(node)
        warmup, _ = client.batch([{"action": "inspect"}])
        decode_batch(warmup)
        start = time.perf_counter()
        calls = screenshots = snapshots = response_bytes = browser_ms = 0
        for actions in workflows(origin)[mode]:
            response, size = client.batch(actions)
            data, image_count = decode_batch(response)
            calls += 1
            screenshots += image_count
            response_bytes += size
            browser_ms += data.get("totalMs", 0)
            snapshots += isinstance(data.get("snapshot"), str)
        elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
        if not any(path.startswith("/submitted?") for path in fixture.requests):
            raise RuntimeError("The fixture never received the submitted form")
        if "Registration complete" not in data.get("snapshot", ""):
            raise RuntimeError("The final accessibility snapshot did not confirm completion")
        return {
            "mode": mode, "elapsed_ms": elapsed_ms, "browser_ms": browser_ms,
            "tool_calls": calls, "screenshots": screenshots,
            "accessible_snapshots": snapshots, "response_bytes": response_bytes,
        }
    finally:
        if client:
            client.close()
        fixture.shutdown()
        fixture.server_close()
        thread.join(timeout=2)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=3, choices=range(1, 6), metavar="1..5")
    args = parser.parse_args(argv)
    node = shutil.which("node.exe" if sys.platform == "win32" else "node")
    if not node or not Path(node).is_absolute():
        parser.error("Node.js 20 or newer must be installed and available on PATH")
    if not (INTEGRATION / "node_modules" / "playwright-core" / "package.json").is_file():
        parser.error("Run python tools/fast-browser-setup.py setup first")

    rows = []
    for trial in range(args.trials):
        modes = ["screenshot-sequential", "accessible-batch"]
        if trial % 2:
            modes.reverse()
        for mode in modes:
            row = run_trial(node, mode)
            row["trial"] = trial + 1
            rows.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
    report = {
        "scope": "Local deterministic form; timings exclude Edge startup and model inference.",
        "comparison": "Screenshot-per-action loop vs one accessible browser_batch call; not a direct Codex default CUA benchmark.",
        "trials": args.trials,
        "median": summarize(rows),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
