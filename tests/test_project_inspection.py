import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from vanguard.project_inspection import code_audit, docs_check, health_check
from vanguard.process import git


def test_health_checks_response_and_rejects_nonlocal_or_redirects():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "https://example.com/")
                self.end_headers()
            else:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ready")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        assert health_check(base, expected_text="ready")["ok"]
        assert not health_check(base, expected_text="missing")["ok"]
        assert not health_check(base + "/redirect")["ok"]
        with pytest.raises(ValueError):
            health_check("https://example.com/")
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_project_audit_and_document_links_are_local_candidates(tmp_path):
    git(tmp_path, "init")
    (tmp_path / "module.py").write_text("def _unused():\n    return 42\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("[missing](missing.md)\n[code](module.py)\n", encoding="utf-8")
    git(tmp_path, "add", "module.py", "README.md")
    assert code_audit(tmp_path)["unused_private"][0]["name"] == "_unused"
    result = docs_check(tmp_path)
    assert len(result["broken_links"]) == 1 and result["broken_links"][0]["target"] == "missing.md"
