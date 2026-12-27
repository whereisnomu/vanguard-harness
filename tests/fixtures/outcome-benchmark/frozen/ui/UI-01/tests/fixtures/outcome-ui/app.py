"""Disposable stdlib settings app with opt-in test-only failure injection."""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


def _read_theme(store_path):
    try:
        value = json.loads(Path(store_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "light"
    theme = value.get("theme") if isinstance(value, dict) else None
    return theme if theme in {"light", "dark"} else "light"


def _page(theme, message="Ready"):
    template = (Path(__file__).with_name("index.html").read_text(encoding="utf-8"))
    return (template.replace("{{theme}}", theme).replace("{{message}}", message)
            .replace("{{light_checked}}", " checked" if theme == "light" else "")
            .replace("{{dark_checked}}", " checked" if theme == "dark" else "")
            .encode("utf-8"))


def create_server(host, port, store_path):
    store_path = Path(store_path)

    class Handler(BaseHTTPRequestHandler):
        def _respond(self, status, body, content_type="text/html; charset=utf-8"):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            request = urlsplit(self.path)
            if request.path != "/":
                self._respond(404, b"Not found", "text/plain; charset=utf-8")
                return
            self._respond(200, _page(_read_theme(store_path)))

        def do_POST(self):
            if urlsplit(self.path).path != "/settings":
                self._respond(404, b"Not found", "text/plain; charset=utf-8")
                return
            try:
                length = min(int(self.headers.get("Content-Length", "0")), 4096)
            except ValueError:
                length = 0
            form = parse_qs(self.rfile.read(length).decode("utf-8", errors="replace"))
            theme = form.get("theme", [""])[0]
            if theme not in {"light", "dark"}:
                self._respond(400, _page(theme if theme in {"light", "dark"} else _read_theme(store_path),
                                         "Error: choose a valid theme"))
                return
            # Test-only failure is deterministic and happens before any store mutation.
            if parse_qs(urlsplit(self.path).query).get("fail") == ["503"]:
                self._respond(503, _page(theme, "Error: settings were not saved. Your selection is kept; try again."))
                return
            store_path.parent.mkdir(parents=True, exist_ok=True)
            store_path.write_text(json.dumps({"theme": "light"}), encoding="utf-8")
            self._respond(200, _page(theme, "Settings saved"))

        def log_message(self, _format, *_args):
            return

    return ThreadingHTTPServer((host, port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--store", type=Path, required=True)
    args = parser.parse_args()
    ThreadingHTTPServer.allow_reuse_address = True
    server = create_server(args.host, args.port, args.store)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
