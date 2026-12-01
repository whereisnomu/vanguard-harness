import socket
import subprocess
import sys

import pytest


@pytest.fixture
def loopback_available():
    listener = socket.socket()
    probe = socket.socket()
    try:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        probe.settimeout(0.5)
        probe.connect(listener.getsockname())
    except OSError as error:
        pytest.skip(f"Worker sandbox denies loopback connections: {error}")
    finally:
        listener.close()
        probe.close()


def test_runtime_starts_ready_loopback_app_and_stops_only_its_process(tmp_path, loopback_available):
    from vanguard.app_runtime import AppRuntime

    script = """
import http.server, sys
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b'ready')
    def log_message(self, *_): pass
http.server.HTTPServer((sys.argv[1], int(sys.argv[2])), Handler).serve_forever()
"""
    unrelated = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    runtime = AppRuntime([sys.executable, "-c", script, "{host}", "{port}"], cwd=tmp_path)
    try:
        runtime.start()
        assert runtime.origin.startswith("http://127.0.0.1:")
        assert runtime.readiness_status == 200
        assert runtime.pid and runtime.pid_identity
        runtime.stop()
        assert runtime.process.poll() is not None
        assert unrelated.poll() is None
    finally:
        runtime.stop()
        unrelated.terminate()
        unrelated.wait(timeout=5)


def test_runtime_bounds_readiness_and_cleans_up_startup_timeout(tmp_path):
    from vanguard.app_runtime import AppRuntime, AppRuntimeError

    unrelated = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    runtime = AppRuntime([sys.executable, "-c", "import time; time.sleep(30)"], cwd=tmp_path, timeout=0.25)
    with pytest.raises(AppRuntimeError, match="readiness"):
        runtime.start()
    assert runtime.process.poll() is not None
    assert unrelated.poll() is None
    unrelated.terminate()
    unrelated.wait(timeout=5)


def test_runtime_refuses_shutdown_after_owned_identity_changes(tmp_path):
    from vanguard.app_runtime import AppRuntime, AppRuntimeError

    runtime = AppRuntime([sys.executable, "-c", "import time; time.sleep(30)"], cwd=tmp_path)
    runtime.process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    runtime.pid = runtime.process.pid
    runtime.pid_identity = (runtime.pid, "different process incarnation")
    with pytest.raises(AppRuntimeError, match="identity mismatch"):
        runtime.stop()
    assert runtime.process.poll() is None
    runtime.process.terminate()
    runtime.process.wait(timeout=5)
