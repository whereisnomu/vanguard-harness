import base64
import json
import time
from pathlib import Path
from threading import Event, Thread

import pytest

from vanguard.cli import worker_for


GOOGLE = "https://www.google.com/search?q=fixture"
DUCKDUCKGO = "https://html.duckduckgo.com/html/?q=fixture"
DUCKDUCKGO_REDIRECT = "https://html.duckduckgo.com/html?q=fixture"
PROBE = "http://127.0.0.1:1/"
TASK = {"id": "test", "role": "researcher", "web_search": True}


class Peer:
    def __init__(self, unsupported=None, redirect=None, redirect_from=GOOGLE, detach=False, unpaused=False,
                 html=None, paused_url=None, wrong_context=False, extra_request=None,
                 subordinate_target=False,
                 html_by_url=None, unexpected_event=None, mixed_reply_event=False,
                 extra_event_field=False, dispose_delay=0):
        self.unsupported = unsupported
        self.redirect = redirect
        self.redirect_from = redirect_from
        self.detach = detach
        self.unpaused = unpaused
        self.html = html
        self.paused_url = paused_url
        self.wrong_context = wrong_context
        self.extra_request = extra_request
        self.subordinate_target = subordinate_target
        self.html_by_url = html_by_url or {}
        self.unexpected_event = unexpected_event
        self.unexpected_event_sent = False
        self.mixed_reply_event = mixed_reply_event
        self.extra_event_field = extra_event_field
        self.dispose_delay = dispose_delay
        self.finished = Event()
        self.contexts = []
        self.disposed = []
        self.transport = []
        self.continuations = []
        self.commands = []

    def __call__(self, conn):
        try:
            self.handle(conn)
        finally:
            self.finished.set()

    def handle(self, conn):
        context = len(self.contexts)
        navigate = None
        offline = {}

        def emit(method, **params):
            conn.send(json.dumps({"method": method, "sessionId": command["sessionId"], "params": params}))

        def emit_root(method, **params):
            event = {"method": method, "params": params}
            if self.extra_event_field and method == "Target.attachedToTarget":
                event["futureField"] = "unexpected"
                self.extra_event_field = False
            conn.send(json.dumps(event))

        def extra_pause():
            emit("Fetch.requestPaused", requestId="background", frameId="root", resourceType="Image",
                 request={"url": "https://unexpected.invalid/pixel", "method": "GET"})

        def pause(**extra):
            reported = self.paused_url if self.paused_url and url != PROBE else url
            emit("Fetch.requestPaused", requestId="request", frameId="root", resourceType="Document",
                 request={"url": reported, "method": "GET"}, **extra)

        for raw in conn:
            command = json.loads(raw)
            method = command["method"]
            params = command.get("params", {})
            self.commands.append(method)
            result = {}
            if method == self.unsupported:
                conn.send(json.dumps({"id": command["id"], "error": {"message": "PRIVATE-SERVICE-DATA"}}))
                continue
            if method == "Target.createBrowserContext":
                context += 1
                self.contexts.append(params)
                result = {"browserContextId": str(context)}
            elif method == "Target.disposeBrowserContext":
                time.sleep(self.dispose_delay)
                self.disposed.append(params["browserContextId"])
                emit_root("Target.detachedFromTarget", sessionId=f"session-{context}")
                emit_root("Target.targetDestroyed", targetId=f"target-{context}")
            elif method == "Target.createTarget":
                assert params == {"url": "about:blank", "browserContextId": str(context)}
                result = {"targetId": f"target-{context}"}
            elif method == "Target.attachToTarget":
                session = f"session-{context}"
                emit_root("Target.attachedToTarget", sessionId=session,
                          targetInfo={"targetId": params["targetId"], "browserContextId": str(context),
                                      "type": "page", "url": "about:blank"},
                          waitingForDebugger=False)
                result = {"sessionId": session}
            elif method == "Target.setAutoAttach" and self.subordinate_target:
                emit("Target.attachedToTarget", sessionId="subordinate", waitingForDebugger=True,
                     targetInfo={"targetId": "subordinate-target", "type": "page", "url": "about:blank"})
            elif method == "Target.getTargetInfo":
                result = {"targetInfo": {"targetId": params["targetId"],
                                         "browserContextId": (
                                             "unexpected" if self.wrong_context else str(context)
                                         ),
                                         "type": "page", "url": "about:blank"}}
            elif method == "Page.enable":
                emit("Page.frameNavigated", frame={"id": "root", "url": "about:blank"})
                if self.unexpected_event and not self.unexpected_event_sent:
                    method, params, session = self.unexpected_event
                    event = {"method": method, "params": params}
                    if session:
                        event["sessionId"] = session
                    conn.send(json.dumps(event))
                    self.unexpected_event_sent = True
            elif method == "Page.getFrameTree":
                result = {"frameTree": {"frame": {"id": "root", "url": "about:blank"}}}
            elif method == "Network.emulateNetworkConditions":
                offline[command["sessionId"]] = params["offline"]
            elif method == "Page.navigate":
                navigate = command["id"]
                url = params["url"]
                if url == PROBE:
                    assert offline[command["sessionId"]]
                else:
                    assert not offline[command["sessionId"]]
                if not (self.unpaused and url == PROBE):
                    emit("Page.frameStartedNavigating", frameId="root", loaderId="loader",
                         navigationType="differentDocument", url=url)
                    emit("Page.frameStartedLoading", frameId="root")
                    if url == PROBE and self.extra_request == "before":
                        extra_pause()
                    pause()
                    if url == PROBE and self.extra_request == "after":
                        extra_pause()
                    continue
                result = {"frameId": "root", "errorText": "net::ERR_INTERNET_DISCONNECTED"}
            elif method == "Fetch.continueRequest":
                self.continuations.append(params.get("requestId"))
                assert params == {"requestId": "request", "interceptResponse": True}
                self.transport.append(url)
                if self.detach:
                    emit("Inspector.detached", reason="PRIVATE-SERVICE-DATA")
                elif self.redirect and url == self.redirect_from:
                    pause(
                        responseStatusCode=302,
                        responseHeaders=[{"name": "Location", "value": self.redirect}],
                    )
                else:
                    pause(
                        responseStatusCode=200,
                        responseHeaders=[{"name": "Content-Type", "value": "text/html"}],
                    )
            elif method == "Fetch.getResponseBody":
                html = ('<div><a href="https://result.invalid/page"><h3>Google result</h3></a>'
                        '<div class="VwiC3b">Google snippet</div></div>' if url == GOOGLE else
                        '<div class="result"><a class="result__a" href="https://result.invalid/page">'
                        'DuckDuckGo result</a><a class="result__snippet">DuckDuckGo snippet</a></div>')
                html = self.html_by_url.get(url, self.html or html)
                result = {"body": base64.b64encode(html.encode()).decode(), "base64Encoded": True}
            elif method == "Fetch.failRequest":
                emit("Page.frameStoppedLoading", frameId="root")
                conn.send(json.dumps({
                    "id": navigate,
                    "sessionId": command["sessionId"],
                    "result": {
                        "frameId": "root",
                        "errorText": "net::ERR_BLOCKED_BY_CLIENT",
                    },
                }))
            reply = {"id": command["id"], "result": result}
            if "sessionId" in command:
                reply["sessionId"] = command["sessionId"]
            if self.mixed_reply_event and method == "Target.createBrowserContext":
                reply["method"] = "Page.frameDetached"
                reply["params"] = {"frameId": "root", "reason": "remove"}
                self.mixed_reply_event = False
            conn.send(json.dumps(reply))


@pytest.fixture
def run_peer(tmp_path, monkeypatch):
    pytest.importorskip("websockets", minversion="15.0.1")
    from websockets.sync.server import serve

    def run(peer, args=None, *, model=None, endpoint=None):
        with serve(peer, "127.0.0.1", 0) as listener:
            thread = Thread(target=listener.serve_forever)
            thread.start()
            try:
                monkeypatch.setenv("OBSCURA_CDP_ENDPOINT",
                                   f"ws://127.0.0.1:{listener.socket.getsockname()[1]}/synthetic")
                search_config = {"enabled": True}
                if endpoint is not None:
                    search_config["endpoint"] = endpoint
                worker = worker_for({"backend": "local"}, {"web_search": search_config}, tmp_path,
                                    context_tokens=65536)
                if model is not None:
                    worker.client = model
                    task = {**TASK, "title": "Search", "prompt": "Search", "paths": ["README.md"],
                            "checks": [["test"]]}
                    return worker(task, tmp_path, {
                        "spec": "Search", "run_dir": str(tmp_path),
                        "skills_root": Path(__file__).resolve().parents[1] / ".agents" / "skills",
                    })
                try:
                    return worker.dispatch("web_search", args if args is not None else {"query": "fixture"},
                                           TASK, tmp_path, {})
                except ValueError as error:
                    return {"error": str(error)}
            finally:
                listener.shutdown()
                thread.join()
                if peer.contexts:
                    assert peer.finished.wait(timeout=5), "synthetic CDP peer did not close"

    return run


def test_cli_worker_searches_both_engines_and_disposes_context(run_peer):
    peer = Peer()

    result = run_peer(peer)

    assert result == {"untrusted": True, "results": [
        {"engine": "google", "title": "Google result", "url": "https://result.invalid/page",
         "snippet": "Google snippet"},
        {"engine": "duckduckgo", "title": "DuckDuckGo result", "url": "https://result.invalid/page",
         "snippet": "DuckDuckGo snippet"},
    ]}
    assert peer.transport == [GOOGLE, DUCKDUCKGO]
    assert peer.contexts == [{"disposeOnDetach": True}, {"disposeOnDetach": True}]
    assert peer.disposed == ["2", "1"]
    assert peer.commands.count("Page.navigate") == peer.commands.count("Fetch.failRequest") == 4
    assert "Network.enable" not in peer.commands
    assert {
        "Network.setBypassServiceWorker", "Network.setCacheDisabled", "Network.emulateNetworkConditions",
    } <= set(peer.commands)


def test_challenge_on_one_engine_fails_instead_of_returning_partial_results(run_peer):
    peer = Peer(html_by_url={
        GOOGLE: "<html><body>Verify you are human</body></html>",
        DUCKDUCKGO: ('<div><a class="result__a" href="https://result.invalid/page">'
                     'DuckDuckGo result</a><a class="result__snippet">DuckDuckGo snippet</a></div>'),
    })

    result = run_peer(peer, args={"query": "fixture", "num_results": 2})

    assert result == {"error": "web_search_failed"}


def test_result_output_overflow_fails_closed(run_peer):
    google_row = ('<div><a href="https://result.invalid/page"><h3>' + "😀" * 256 + '</h3></a>'
                  '<div class="VwiC3b">' + "🚀" * 512 + "</div></div>")
    duckduckgo_row = ('<div><a class="result__a" href="https://result.invalid/page">' + "😀" * 256 + '</a>'
                      '<a class="result__snippet">' + "🚀" * 512 + "</a></div>")
    peer = Peer(html_by_url={GOOGLE: google_row * 10, DUCKDUCKGO: duckduckgo_row * 10})
    result = run_peer(peer, args={"query": "fixture", "num_results": 10})

    assert result == {"error": "web_search_failed"}


@pytest.mark.parametrize("endpoint", [
    "ws://203.0.113.9/devtools/browser",
    "ws://cdp.public.invalid/devtools/browser",
])
def test_localworker_rejects_non_private_plaintext_endpoint_before_connect(run_peer, monkeypatch, endpoint):
    pytest.importorskip("websockets", minversion="15.0.1")
    from websockets.asyncio.client import connect as WebSocketConnect

    attempted = []

    class NoConnection(WebSocketConnect):
        def __init__(self, *args, **kwargs):
            attempted.append(True)
            raise RuntimeError("unexpected connection attempt")

    monkeypatch.setattr("websockets.asyncio.client.connect", NoConnection)
    result = run_peer(Peer(), endpoint=endpoint)

    assert result == {"error": "web_search_failed"}
    assert not attempted


@pytest.mark.parametrize("event", [
    ("Page.frameDetached", {"frameId": "root", "reason": "remove"}, "session-1"),
    ("Fetch.authRequired", {"requestId": "auth"}, "session-1"),
    ("Target.targetDestroyed", {"targetId": "target-1"}, None),
    ("Network.unexpectedEvent", {}, "session-1"),
    ("Browser.downloadProgress", {}, None),
    ("Page.frameNavigated", {"frame": {"url": "about:blank"}}, None),
])
def test_unexpected_protocol_event_aborts_search(run_peer, event):
    peer = Peer(unexpected_event=event)

    assert run_peer(peer) == {"error": "web_search_failed"}
    assert peer.continuations == []
    assert peer.transport == []
    assert peer.disposed == ["1"]


def test_command_reply_cannot_smuggle_an_event(run_peer):
    peer = Peer(mixed_reply_event=True)

    assert run_peer(peer) == {"error": "web_search_failed"}
    assert peer.continuations == []
    assert peer.transport == []
    assert peer.contexts == [{"disposeOnDetach": True}]
    assert peer.disposed == []


def test_event_cannot_include_unrecognized_envelope_fields(run_peer):
    peer = Peer(extra_event_field=True)

    assert run_peer(peer) == {"error": "web_search_failed"}
    assert peer.continuations == []
    assert peer.transport == []


def test_localworker_model_turn_uses_search_tool_and_returns_fixture_results(run_peer, tmp_path):
    class Model:
        model = "synthetic"

        def __init__(self):
            self.calls = 0
            self.schemas = []

        def complete(self, messages, tools=None):
            self.calls += 1
            self.schemas.append({tool["function"]["name"] for tool in tools})
            if self.calls == 1:
                return {"role": "assistant", "content": None, "tool_calls": [{
                    "id": "search", "function": {"name": "web_search", "arguments": '{"query":"fixture"}'},
                }]}, {}
            assert any(message.get("role") == "tool" for message in messages)
            return {"role": "assistant", "content": "Search complete."}, {}

    model = Model()
    result = run_peer(Peer(), model=model)

    assert result["summary"] == "Search complete."
    assert model.calls == 2
    assert all("web_search" in tools for tools in model.schemas)
    checkpoint = tmp_path / "checkpoints" / "test-1"
    state = json.loads((checkpoint / "state.json").read_text(encoding="utf-8"))
    tool_call = next(call for message in state["messages"] for call in message.get("tool_calls", []))
    assert json.loads(tool_call["function"]["arguments"]) == {"query": "fixture"}
    journal = (checkpoint / "journal.jsonl").read_text(encoding="utf-8").splitlines()
    entries = [json.loads(line) for line in journal]
    intent, = [entry for entry in entries if entry.get("phase") == "intent"]
    arguments = intent["call"]["function"]["arguments"]
    assert json.loads(arguments) == {"_vanguard_redacted": True}
    assert "fixture" not in arguments


@pytest.mark.parametrize("peer", [Peer(unsupported="Fetch.enable"), Peer(unpaused=True)])
def test_missing_interception_coverage_blocks_both_engines(run_peer, peer):
    assert run_peer(peer) == {"error": "web_search_failed"}
    assert not peer.transport
    assert peer.disposed == ["1"]


def test_target_outside_disposable_context_blocks_transport(run_peer):
    peer = Peer(wrong_context=True)
    assert run_peer(peer) == {"error": "web_search_failed"}
    assert not peer.transport
    assert peer.disposed == ["1"]


@pytest.mark.parametrize("order", ["before", "after"])
def test_browser_originated_subresource_stays_paused_during_interception_probe(run_peer, order):
    peer = Peer(extra_request=order)

    assert run_peer(peer) == {"error": "web_search_failed"}
    assert peer.continuations == []
    assert peer.transport == []
    assert peer.disposed == ["1"]


def test_search_allows_bounded_delayed_context_cleanup(run_peer):
    peer = Peer(dispose_delay=0.4)

    assert len(run_peer(peer)["results"]) == 2
    assert peer.disposed == ["2", "1"]


def test_subordinate_target_event_aborts_before_any_request_is_continued(run_peer):
    peer = Peer(subordinate_target=True)

    assert run_peer(peer) == {"error": "web_search_failed"}
    assert peer.continuations == []
    assert peer.transport == []
    assert peer.disposed == ["1"]


def test_redirect_is_blocked_then_independently_intercepted(run_peer):
    peer = Peer(redirect="/html?q=fixture", redirect_from=DUCKDUCKGO)
    assert len(run_peer(peer)["results"]) == 2
    assert peer.transport == [GOOGLE, DUCKDUCKGO, DUCKDUCKGO_REDIRECT]
    assert peer.commands.count("Fetch.failRequest") == 5


@pytest.mark.parametrize("destination", [
    "https://unapproved.invalid/path",
    "http://www.google.com/search?q=fixture",
    "https://www.google.com/search?q=a",
    "/search?q=fixture&next=other",
])
def test_misdirected_redirect_cannot_reach_transport(run_peer, destination):
    peer = Peer(redirect=destination)
    assert run_peer(peer) == {"error": "web_search_failed"}
    assert peer.transport == [GOOGLE]
    assert peer.disposed == ["2", "1"]


def test_unexpected_paused_destination_is_denied_before_transport(run_peer):
    peer = Peer(paused_url="https://result.invalid/page")
    assert run_peer(peer) == {"error": "web_search_failed"}
    assert not peer.transport


def test_detach_while_intercepting_aborts_and_sanitizes_error(run_peer):
    peer = Peer(detach=True)
    assert run_peer(peer) == {"error": "web_search_failed"}
    assert peer.transport == [GOOGLE]
    assert peer.disposed == ["2", "1"]


def test_oversized_snapshot_aborts_and_disposes_contexts(run_peer):
    peer = Peer(html="X" * (512 * 1024 + 1))
    assert run_peer(peer) == {"error": "web_search_failed"}
    assert peer.transport == [GOOGLE]
    assert peer.disposed == ["2", "1"]


def test_result_count_and_fields_are_bounded(run_peer):
    google_html = ('<div><a href="https://result.invalid/page"><h3>' + "T" * 1024 + '</h3></a>'
                   '<div class="VwiC3b">' + "S" * 1024 + '</div></div>')
    duckduckgo_html = ('<div><a class="result__a" href="https://result.invalid/page">' + "T" * 1024 + '</a>'
                       '<a class="result__snippet">' + "S" * 1024 + '</a></div>')
    peer = Peer(html_by_url={GOOGLE: google_html, DUCKDUCKGO: duckduckgo_html})
    result = run_peer(peer, {"query": "fixture", "num_results": 1})
    assert result == {"untrusted": True, "results": [
        {"engine": "google", "title": "T" * 256, "url": "https://result.invalid/page", "snippet": "S" * 512}
    ]}
