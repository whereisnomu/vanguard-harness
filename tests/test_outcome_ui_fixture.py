import json
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import importlib.util

APP_PATH = Path(__file__).parent / "fixtures" / "outcome-ui" / "app.py"
SPEC = importlib.util.spec_from_file_location("outcome_ui_app", APP_PATH)
APP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(APP)


def test_theme_persists_across_server_restart_and_503_does_not_mutate_store(tmp_path):
    store = tmp_path / "settings.json"

    def serve_once():
        server = APP.create_server("127.0.0.1", 0, store)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        return server, thread, f"http://127.0.0.1:{server.server_port}"

    server, thread, origin = serve_once()
    try:
        with urlopen(origin + "/") as response:
            assert response.status == 200
            assert b'aria-live="polite"' in response.read()
        request = Request(origin + "/settings", data=b"theme=dark", method="POST",
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
        with urlopen(request) as response:
            assert response.status == 200
        before = store.read_bytes()
        try:
            urlopen(origin + "/?fail=503")
        except HTTPError as error:
            assert error.code == 503
        else:
            raise AssertionError("injected failure must return 503")
        assert store.read_bytes() == before
    finally:
        server.shutdown()
        thread.join()
        server.server_close()

    server, thread, origin = serve_once()
    try:
        with urlopen(origin + "/") as response:
            html = response.read().decode()
            assert response.status == 200
            assert 'value="dark" selected' in html
            assert json.loads(store.read_text()) == {"theme": "dark"}
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
