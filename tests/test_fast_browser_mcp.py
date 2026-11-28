"""Public stdio contract for the task-scoped browser server."""
import json
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parents[1] / "integrations/fast-browser/server.cjs"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is needed for the MCP server")


def request(identifier, method, params=None):
    return {"jsonrpc": "2.0", "id": identifier, "method": method, "params": params or {}}


def exchange(*messages, env=None, server=SERVER):
    wire = "".join((message if isinstance(message, str) else json.dumps(message)) + "\n"
                   for message in messages)
    result = subprocess.run([NODE, str(server)], input=wire, capture_output=True,
                            encoding="utf-8", env=env, timeout=25)
    assert result.returncode == 0, result.stderr
    return [json.loads(line) for line in result.stdout.splitlines()]


def initialize():
    return request(1, "initialize", {"protocolVersion": "2024-11-05",
                                    "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}})


def test_initialize_and_list_only_browser_batch():
    init, listing = exchange(initialize(), request(2, "tools/list"))
    assert init["result"]["protocolVersion"] == "2024-11-05"
    assert "tools" in init["result"]["capabilities"]
    assert [tool["name"] for tool in listing["result"]["tools"]] == ["browser_batch"]


def browser_call(identifier, actions):
    return request(identifier, "tools/call",
                   {"name": "browser_batch", "arguments": {"actions": actions}})


def test_rejects_malformed_and_oversized_input_then_recovers():
    malformed, oversized, _, batch, navigation, ping = exchange(
        "{", "x" * 65537, initialize(),
        browser_call(2, [{"action": "inspect"}] * 17),
        browser_call(3, [{"action": "navigate"}]),
        request(4, "ping"),
    )
    assert malformed["error"]["code"] == -32700
    assert oversized["error"]["code"] == -32600
    assert batch["error"]["code"] == -32602
    assert navigation["error"]["code"] == -32602
    assert ping["result"] == {}


@pytest.fixture
def browser_fixture(tmp_path):
    # Resolve the fake package through Node's ordinary project-local dependency lookup.
    for source in SERVER.parent.glob("*.cjs"):
        shutil.copy(source, tmp_path)
    package = tmp_path / "node_modules/playwright-core"
    package.mkdir(parents=True)
    trace = tmp_path / "trace.jsonl"
    (package / "index.js").write_text(r"""
const fs = require("node:fs");
const { spawn } = require("node:child_process");
exports.chromium = {
  async launchPersistentContext(profile, options) {
    const record = (entry) => fs.appendFileSync(process.env.BROWSER_TRACE, JSON.stringify(entry) + "\n");
    if (process.env.FAIL_LAUNCH) {
      record({ profile });
      throw Error("fixture launch failure");
    }
    const child = spawn(process.execPath, ["-e", "setInterval(() => {}, 1000)"], {stdio: "ignore"});
    record({ profile, headed: options.headless === false, pid: child.pid });
    const page = { locator: () => ({ ariaSnapshot: async () => '- document' }) };
    return {
      route: async () => {},
      routeWebSocket: async () => {},
      on: () => {},
      pages: () => [page],
      async close() {
        await new Promise((resolve) => {
          child.once("exit", resolve);
          child.kill();
        });
        record({ closed: true });
      }
    };
  },
};
""", encoding="utf-8")
    return tmp_path / SERVER.name, trace, {**os.environ, "BROWSER_TRACE": str(trace)}


def trace_entries(trace):
    return [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines()]


def process_alive(pid):
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.windll.kernel32
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = kernel.OpenProcess(0x00100000, False, pid)
        if not handle:
            return False
        try:
            return kernel.WaitForSingleObject(handle, 0) == 258
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.parametrize("close_mode", ["eof", "cancel"])
def test_one_headed_session_is_reused_and_cleaned(browser_fixture, close_mode):
    server, trace, env = browser_fixture
    with subprocess.Popen([NODE, str(server)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, encoding="utf-8", env=env) as proc:
        try:
            def send(message):
                proc.stdin.write(json.dumps(message) + "\n")
                proc.stdin.flush()

            send(initialize())
            send(request(2, "tools/list"))
            # Read responses on a helper thread so a stalled server fails the check.
            with ThreadPoolExecutor(max_workers=1) as reader:
                def receive():
                    future = reader.submit(proc.stdout.readline)
                    try:
                        return json.loads(future.result(timeout=20))
                    except TimeoutError:
                        proc.kill()
                        raise

                receive()
                receive()
                assert not trace.exists()
                for identifier in (3, 4):
                    send(browser_call(identifier, [{"action": "inspect"}]))
                    result = receive()["result"]
                    payload = json.loads(result["content"][0]["text"])
                    assert payload["snapshot"] == "- document"
                    assert 0 <= payload["steps"][0]["ms"] <= payload["totalMs"]

            launch, = trace_entries(trace)
            assert launch["headed"]
            assert Path(launch["profile"]).is_dir()
            assert process_alive(launch["pid"])
            if close_mode == "cancel" and os.name != "nt":
                proc.terminate()
            elif close_mode == "cancel":
                # A child holding the parent's pipe handle is killed by the test
                # controller. The server should get EOF and clean up on its own.
                with subprocess.Popen(
                    [NODE, "-e", "setInterval(() => {}, 1000)"], stdout=proc.stdin,
                    stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                ) as parent:
                    proc.stdin.close()
                    parent.terminate()
                    parent.wait(timeout=10)
            else:
                proc.stdin.close()
            assert proc.wait(timeout=20) == 0, proc.stderr.read()
            assert trace_entries(trace)[-1] == {"closed": True}
            assert not process_alive(launch["pid"])
            assert not Path(launch["profile"]).exists()
        finally:
            if proc.poll() is None:
                proc.stdin.close()
                try:
                    proc.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    proc.kill()


def test_launch_failure_is_a_tool_error_and_removes_profile(browser_fixture):
    server, trace, env = browser_fixture
    result = subprocess.run(
        [NODE, str(server)],
        input="\n".join(map(json.dumps, [initialize(), browser_call(2, [{"action": "inspect"}]),
                                         request(3, "ping")])) + "\n",
        capture_output=True, encoding="utf-8", env={**env, "FAIL_LAUNCH": "1"}, timeout=25,
    )
    assert result.returncode == 0, result.stderr
    _, failure, ping = map(json.loads, result.stdout.splitlines())
    assert failure["result"]["isError"] is True
    assert "launch" in failure["result"]["content"][0]["text"].lower()
    assert ping["result"] == {}
    launch, = trace_entries(trace)
    assert not Path(launch["profile"]).exists()


@pytest.mark.skipif(os.environ.get("VANGUARD_TEST_HEADED_EDGE") != "1",
                    reason="Requires the pinned adapter, installed Edge and an interactive desktop")
def test_headed_edge_stdio_smoke_and_profile_cleanup(tmp_path):
    # The managed Windows TEMP path already uses much of Edge's path budget.
    profile_root = tmp_path.parent
    before = set(profile_root.glob("vanguard-fast-browser-*"))
    env = {**os.environ, "TEMP": str(profile_root), "TMP": str(profile_root),
           "TMPDIR": str(profile_root),
           "DEBUG": "pw:browser"}
    wire = "\n".join(map(json.dumps, [initialize(), browser_call(2, [{"action": "inspect"}])])) + "\n"
    log = tmp_path / "edge.log"
    with log.open("wb") as diagnostics:
        try:
            completed = subprocess.run([NODE, str(SERVER)], input=wire, stdout=subprocess.PIPE,
                                       stderr=diagnostics, encoding="utf-8", env=env, timeout=25)
        except subprocess.TimeoutExpired:
            pytest.fail(log.read_text(encoding="utf-8", errors="replace"))
    assert completed.returncode == 0, log.read_text(encoding="utf-8", errors="replace")
    _, first = map(json.loads, completed.stdout.splitlines())
    result = first["result"]
    assert not result.get("isError"), log.read_text(encoding="utf-8", errors="replace")
    payload = json.loads(result["content"][0]["text"])
    assert isinstance(payload["snapshot"], str)
    launched = re.findall(r"<launched> pid=(\d+)", log.read_text(encoding="utf-8", errors="replace"))
    assert len(launched) == 1
    assert not process_alive(int(launched[0]))
    assert set(profile_root.glob("vanguard-fast-browser-*")) == before
