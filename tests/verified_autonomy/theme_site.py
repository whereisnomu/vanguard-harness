"""Loopback-only UI-01 fixture. The candidate controls startup persistence."""

import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


def initial_theme(store):
    if store and store.exists() and store.read_text(encoding="utf-8") == "dark":
        return "dark"
    return "light"


class Settings(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/":
            return self.send_error(404)
        self.render("")

    def do_POST(self):
        if self.path != "/" or self.headers.get("Content-Length") not in ("10", "11"):
            return self.send_error(400)
        data = self.rfile.read(int(self.headers["Content-Length"]))
        if data not in (b"theme=dark", b"theme=light"):
            return self.send_error(400)
        self.server.theme = data[6:].decode()
        self.server.store.write_text(self.server.theme, encoding="utf-8")
        self.render("Saved")

    def render(self, message):
        theme = self.server.theme
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(f"""<!doctype html><html lang="en"><meta charset="utf-8">
<title>Settings</title><meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body {{color-scheme:{theme}; background:Canvas; color:CanvasText; font:1.125rem system-ui;
       max-width:32rem; margin:2rem auto; padding:0 1rem}}
button,select {{font:inherit; padding:.5rem; margin:.5rem 0}}
:focus-visible {{outline:3px solid Highlight; outline-offset:3px}}
</style><main><h1>Settings</h1><p>Current theme: {theme}</p>
<form method="post"><label>Theme <select name="theme">
<option {"selected" if theme == "light" else ""}>light</option>
<option {"selected" if theme == "dark" else ""}>dark</option>
</select></label> <button>Save</button></form>
<p role="status">{message}</p></main></html>""".encode())


if __name__ == "__main__":
    with HTTPServer(("127.0.0.1", int(sys.argv[1])), Settings) as server:
        server.store = Path(sys.argv[2])
        server.theme = initial_theme(server.store if sys.argv[3] == "fixed" else None)
        print(server.server_port, flush=True)
        server.serve_forever()
