"""Exercise the real loopback proxy through the MCP transport."""

import json
import os
import shutil
import socket
import subprocess
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from test_fast_browser_mcp import NODE, SERVER, browser_call, exchange, initialize, request

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is needed for the MCP server")


@contextmanager
def local_server(redirect=None, host="127.0.0.1", pages=None):
    hits = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            location = redirect(self) if callable(redirect) else redirect
            self.send_response(302 if location else 200)
            if location:
                self.send_header("Location", location)
            if pages and self.path == "/download":
                self.send_header("Content-Disposition", 'attachment; filename="blocked.txt"')
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            if pages:
                self.wfile.write(pages.get(self.path, "").encode())

    class Server(ThreadingHTTPServer):
        address_family = socket.AF_INET6 if host == "::1" else socket.AF_INET

    with Server((host, 0), Handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            url_host = "[::1]" if host == "::1" else host
            yield f"http://{url_host}:{server.server_port}", hits
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture(scope="module")
def loopback_available():
    probe = subprocess.run([NODE, "-e", """
const net = require("node:net");
const server = net.createServer(socket => socket.end());
server.listen(0, "127.0.0.1", () => {
  const client = net.connect(server.address().port, "127.0.0.1");
  client.on("error", error => { console.error(error.code); process.exitCode = 1; server.close(); });
  client.on("end", () => server.close());
});
"""], capture_output=True, text=True, timeout=5)
    if probe.stderr.strip() in {"EACCES", "EPERM"}:
        pytest.skip("Worker sandbox denies Node loopback connections")
    assert probe.returncode == 0, probe.stderr


@pytest.fixture
def origin_adapter(tmp_path, loopback_available):
    for source in SERVER.parent.glob("*.cjs"):
        shutil.copy(source, tmp_path)
    package = tmp_path / "node_modules/playwright-core"
    package.mkdir(parents=True)
    # The browser double speaks HTTP to the actual proxy and follows redirects.
    (package / "index.js").write_text(r"""
const http = require("node:http");
exports.chromium = {
  async launchPersistentContext(_profile, options) {
    const arg = options.args.find(value => value.startsWith("--proxy-server="));
    const proxy = new URL(arg.split("=")[1]);
    function visit(url) {
      if (url.startsWith("https:")) {
        return new Promise((resolve, reject) => {
          const req = http.request(proxy, { path: new URL(url).host, method: "CONNECT", agent: false });
          req.on("error", reject);
          req.on("connect", (response, socket) => {
            socket.destroy();
            if (response.statusCode === 200) resolve();
            else reject(Error("Tunnel blocked"));
          });
          req.end();
        });
      }
      return new Promise((resolve, reject) => {
        const req = http.request(proxy, { path: url, agent: false });
        req.on("error", reject);
        req.on("response", response => {
          response.resume();
          if (response.statusCode === 302) resolve(visit(response.headers.location));
          else if (response.statusCode !== 200) reject(Error("Blocked"));
          else resolve();
        });
        req.end();
      });
    }
    const page = {
      goto: async url => { if (url !== "about:blank") await visit(url); },
      locator: () => ({ ariaSnapshot: async () => "- document" }),
    };
    return {
      route: async () => {}, routeWebSocket: async () => {}, on: () => {},
      pages: () => [page], close: async () => {},
    };
  },
};
""", encoding="utf-8")
    return tmp_path / SERVER.name


def navigate(identifier, url):
    return browser_call(identifier, [{"action": "navigate", "url": url}])


def payload(response):
    return json.loads(response["result"]["content"][0]["text"])


def test_redirect_cannot_connect_to_another_port_until_explicit_navigation(origin_adapter):
    with local_server() as (target, target_hits), local_server(target + "/redirected") as (source, source_hits):
        _, blocked, allowed = exchange(
            initialize(), navigate(2, source), navigate(3, target + "/explicit"),
            server=origin_adapter,
        )
    assert blocked["result"]["isError"]
    assert payload(blocked)["failedIndex"] == 0
    assert source_hits == ["/"]
    assert target_hits == ["/explicit"]
    assert payload(allowed)["steps"][0]["action"] == "navigate"


def test_rejects_deceptive_and_malformed_urls_before_opening_browser():
    urls = [
        "http://localhost.evil.invalid/", "http://localhost@127.0.0.1/",
        "http://127.0.0.1@elsewhere.invalid/", "http://127.1/", "http://2130706433/",
        "http://0x7f000001/", "http://%6cocalhost/", "http://[::ffff:127.0.0.1]/",
        "http://localhost:0/", "http://localhost:65536/", "http://localhost:/",
        "http://localhost/%zz", "http://localhost\\@elsewhere.invalid/",
        "http:///localhost/", " http://localhost/", "http://local\nhost/",
        "file:///localhost", "ws://localhost/", "//localhost/",
    ]
    _, *responses, ping = exchange(
        initialize(), *(navigate(i, url) for i, url in enumerate(urls, 2)), request(99, "ping"),
    )
    assert all(response["error"]["code"] == -32602 for response in responses)
    assert ping["result"] == {}


@pytest.mark.parametrize("redirect_variant", ["scheme", "host"])
def test_redirect_cannot_change_scheme_or_host(origin_adapter, redirect_variant):
    # A redirect to the same listening socket still crosses the origin boundary.
    def alternate(origin):
        if redirect_variant == "scheme":
            return origin.replace("http:", "https:")
        return origin.replace("127.0.0.1", "localhost")

    def redirect(handler):
        if handler.path == "/redirect":
            return alternate("http://" + handler.headers["Host"]) + "/blocked"
        return None

    with local_server(redirect=redirect) as (target, target_hits):
        _, blocked, allowed = exchange(initialize(), navigate(2, target + "/redirect"),
                                       navigate(3, alternate(target) + "/explicit"), server=origin_adapter)
    assert blocked["result"]["isError"]
    assert not allowed["result"].get("isError"), payload(allowed)
    # For HTTPS the adapter verifies the CONNECT handshake, without making a TLS request.
    assert target_hits == (["/redirect", "/explicit"] if redirect_variant == "host" else ["/redirect"])


@pytest.mark.parametrize(("bind", "authority"), [
    ("127.0.0.1", "localhost"), ("127.0.0.1", "127.0.0.1"), ("::1", "[::1]"),
])
def test_accepts_loopback_authorities(origin_adapter, bind, authority):
    if bind == "::1":
        with socket.socket(socket.AF_INET6) as probe:
            try:
                probe.bind(("::1", 0))
            except OSError as error:
                pytest.skip(f"IPv6 loopback unavailable: {error}")
    with local_server(host=bind) as (origin, hits):
        port = origin.rsplit(":", 1)[1]
        _, response = exchange(initialize(), navigate(2, f"http://{authority}:{port}/ok"),
                               server=origin_adapter)
    assert not response["result"].get("isError"), payload(response)
    assert hits == ["/ok"]


@pytest.mark.skipif(os.environ.get("VANGUARD_TEST_HEADED_EDGE") != "1",
                    reason="Requires the pinned adapter, installed Edge and an interactive desktop")
def test_headed_browser_blocks_alternate_request_paths(loopback_available, tmp_path):
    with local_server() as (blocked, blocked_hits):
        pages = {"/": f"""
<img src="{blocked}/image">
<iframe src="{blocked}/frame"></iframe>
<script>
window.open('/popup');
window.open('{blocked}/popup');
navigator.serviceWorker.register('/worker.js').catch(() => {{}});
new WebSocket(location.origin.replace('http:', 'ws:') + '/socket');
</script>
<p>Local page loaded</p>
"""}
        with local_server(pages=pages) as (allowed, allowed_hits):
            profile_root = str(tmp_path.parent)
            env = {**os.environ, "TEMP": profile_root, "TMP": profile_root, "TMPDIR": profile_root}
            _, page, download = exchange(initialize(), navigate(2, allowed), navigate(3, allowed + "/download"),
                                         env=env)
    assert "Local page loaded" in payload(page)["snapshot"]
    assert download["result"]["isError"]
    assert "/download" in allowed_hits
    assert {"/popup", "/worker.js", "/socket"}.isdisjoint(allowed_hits)
    assert blocked_hits == []
