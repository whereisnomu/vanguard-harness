"""Loopback-only review server. Uploaded names and paths are never used."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import json
import re
import tempfile
import uuid

from ..core.bank import extract_freeform, export_bank, read_json
from ..core.scan import MAX_BYTES

_ASSETS = {"/": ("index.html", "text/html; charset=utf-8"),
           "/app.js": ("app.js", "text/javascript; charset=utf-8"),
           "/style.css": ("style.css", "text/css; charset=utf-8")}
_DOWNLOADS = {"bank.svg": "image/svg+xml", "preview.pdf": "application/pdf",
              "profile.json": "application/json"}
_CROP = re.compile(r"/crop/(p[0-9]{3}-c[0-9]{2})")


class ReviewSession:
    def __init__(self):
        self.temp = None
        self.folder = None
        self.profile = None
        self.ids = set()

    def close(self):
        if self.temp:
            self.temp.cleanup()
        self.temp = self.folder = self.profile = None
        self.ids = set()

    def upload(self, data):
        temp = tempfile.TemporaryDirectory(prefix="handwriting-studio-")
        root = Path(temp.name)
        try:
            source = root / "upload"
            source.write_bytes(data)
            folder = root / "review"
            result = extract_freeform(source, None, folder)
            records = read_json(folder / "manifest.json")["candidates"]
        except Exception:
            temp.cleanup()
            raise
        self.close()
        self.temp, self.folder = temp, folder
        self.ids = {r["id"] for r in records}
        return {"summary": result, "candidates": [
            {"id": r["id"], "text": r["text"], "flags": r["flags"]} for r in records]}

    def export(self, payload):
        if not self.folder or not isinstance(payload, dict) or payload.get("confirmed") is not True:
            raise ValueError("Confirm the reviewed samples first")
        if set(payload) - {"confirmed", "decisions", "text"}:
            raise ValueError("Unexpected export fields")
        target = self.folder.parent / ("profile-" + uuid.uuid4().hex)
        result = export_bank(self.folder, payload.get("decisions"), target, text=payload.get("text") or None)
        self.profile = target
        return {"summary": result, "downloads": [name for name in _DOWNLOADS if (target / name).is_file()]}


class LocalServer(HTTPServer):
    def __init__(self, port=0):
        self.review = ReviewSession()
        super().__init__(("127.0.0.1", port), Handler)

    def server_close(self):
        self.review.close()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    server_version = "HandwritingStudio"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(20)

    def log_message(self, format, *args):
        pass

    def _host(self):
        hosts = self.headers.get_all("Host", [])
        port = self.server.server_address[1]
        if len(hosts) != 1 or hosts[0] not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return None
        return hosts[0]

    def _send(self, status, data, mime, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self'; "
                         "img-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
                         "base-uri 'none'; form-action 'self'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status, value):
        self._send(status, json.dumps(value, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def do_GET(self):
        if not self._host():
            return self._json(403, {"error": "Invalid host"})
        if self.path in _ASSETS:
            name, mime = _ASSETS[self.path]
            return self._send(200, (Path(__file__).parent / name).read_bytes(), mime)
        match = _CROP.fullmatch(self.path)
        session = self.server.review
        if match and session.folder and match[1] in session.ids:
            return self._send(200, (session.folder / "crops" / (match[1] + ".png")).read_bytes(), "image/png")
        if self.path.startswith("/download/"):
            name = self.path.removeprefix("/download/")
            if name in _DOWNLOADS and session.profile and (session.profile / name).is_file():
                return self._send(200, (session.profile / name).read_bytes(), _DOWNLOADS[name], name)
        self._json(404, {"error": "Not found"})

    def do_POST(self):
        host = self._host()
        if not host or self.headers.get_all("Origin", []) != [f"http://{host}"]:
            return self._json(403, {"error": "Invalid origin"})
        if self.path not in ("/api/upload", "/api/export"):
            return self._json(404, {"error": "Not found"})
        lengths = self.headers.get_all("Content-Length", [])
        if self.headers.get("Transfer-Encoding") or len(lengths) != 1 or len(lengths[0]) > 9 or not lengths[0].isdecimal():
            return self._json(400, {"error": "Invalid length"})
        size = int(lengths[0])
        limit = MAX_BYTES if self.path == "/api/upload" else 128 * 1024
        if not 0 < size <= limit:
            return self._json(413, {"error": "Request too large"})
        mime = self.headers.get_content_type()
        if (self.path == "/api/upload" and mime != "application/octet-stream") or (
                self.path == "/api/export" and mime != "application/json"):
            return self._json(415, {"error": "Unsupported content type"})
        try:
            body = self.rfile.read(size)
            if len(body) != size:
                raise ValueError("Incomplete request")
            result = (self.server.review.upload(body) if self.path == "/api/upload"
                      else self.server.review.export(json.loads(body)))
            self._json(200, result)
        except (ValueError, TypeError, KeyError, OSError, RecursionError):
            self._json(400, {"error": "Could not process this request. Check the image or review labels."})


def serve_local(port=8765):
    with LocalServer(port) as server:
        print(f"Handwriting Studio: http://127.0.0.1:{server.server_address[1]}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0