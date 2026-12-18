"""Search-only Obscura CDP client. Engine documents stay paused in the network stack."""

import asyncio
import base64
import ipaddress
import json
import logging
import unicodedata
from collections import deque
from contextlib import AsyncExitStack, asynccontextmanager
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlencode, urlsplit

ENGINES = {
    "google": ("www.google.com", "/search", ("/search",)),
    "duckduckgo": ("html.duckduckgo.com", "/html/", ("/html/", "/html")),
}
INTERCEPTION_PROBE_URL = "http://127.0.0.1:1/"
MESSAGE_BYTES = 1024 * 1024
BODY_BYTES = 512 * 1024
OUTPUT_BYTES = 32 * 1024
TIME_SECONDS = 15
CLEANUP_SECONDS = 0.25
MAX_MESSAGES = 256
MAX_REDIRECTS = 2
MAX_CALLS = 3
FAILED = "web_search_failed"
INVALID = "web_search_invalid_arguments"
PRIVATE_CDP_NETWORKS = tuple(ipaddress.ip_network(value) for value in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "fc00::/7", "::1/128",
))
# The CDP transport logs every frame at debug level; keep it out of the app log.
CDP_LOG = logging.getLogger(f"{__name__}.cdp")
CDP_LOG.setLevel(logging.CRITICAL + 1)
CDP_LOG.propagate = False


class ProtocolError(Exception):
    pass


def validate_arguments(args):
    if not isinstance(args, dict) or args.keys() - {"query", "num_results"}:
        raise ValueError(INVALID)
    query, count = args.get("query"), args.get("num_results", 10)
    if (not isinstance(query, str) or not query.strip() or len(query) > 256
            or any(unicodedata.category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for c in query)
            or len(query.encode("utf-8")) > 1024 or type(count) is not int or not 1 <= count <= 10):
        raise ValueError(INVALID)
    return query, count


def split_url(value):
    if (not isinstance(value, str) or not value or len(value) > 4096
            or any(c.isspace() or unicodedata.category(c).startswith("C") or c == "\\" for c in value)):
        raise ValueError("Invalid URL")
    url = urlsplit(value)
    if not url.hostname or url.username is not None or url.password is not None:
        raise ValueError("Invalid URL")
    _ = url.port
    return url


def search_url(engine, query, value=None):
    host, path, paths = ENGINES[engine]
    encoded = urlencode({"q": query})
    if value is None:
        return f"https://{host}{path}?{encoded}"
    url = split_url(value)
    if (url.scheme != "https" or url.netloc != host or url.path not in paths
            or url.query != encoded or "#" in value):
        raise ProtocolError
    return value


def validate_endpoint(endpoint):
    url = split_url(endpoint)
    if url.scheme not in {"ws", "wss"} or not url.path.startswith("/") or "?" in endpoint or "#" in endpoint:
        raise ProtocolError
    if url.scheme == "ws":
        try:
            address = ipaddress.ip_address(url.hostname)
        except ValueError:
            raise ProtocolError from None
        if isinstance(address, ipaddress.IPv6Address) and address.scope_id is not None:
            raise ProtocolError
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        if not any(address in network for network in PRIVATE_CDP_NETWORKS):
            raise ProtocolError
    return url


def reference(engine, href):
    try:
        if engine == "google" and href.startswith("/url?"):
            href = parse_qs(urlsplit(href).query, max_num_fields=16).get("q", [""])[0]
        if engine == "duckduckgo" and href.startswith(("//duckduckgo.com/l/?", "https://duckduckgo.com/l/?")):
            href = parse_qs(urlsplit(href).query, max_num_fields=16).get("uddg", [""])[0]
        if len(href) <= 2048 and split_url(href).scheme in {"http", "https"}:
            return href
    except ValueError:
        pass
    return None


class Results(HTMLParser):
    """Extract passive records from an intercepted HTML response snapshot."""

    VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
    HIDDEN = frozenset({"script", "style", "template", "iframe", "noscript", "svg"})

    def __init__(self, engine, limit):
        super().__init__(convert_charrefs=True)
        self.engine, self.limit = engine, limit
        self.stack = []
        self.records = []
        self.snippet_target = None

    def handle_starttag(self, tag, attrs):
        if tag in self.VOID:
            return
        if len(self.stack) >= 128:
            raise ProtocolError
        attrs = dict(attrs)
        classes = set((attrs.get("class") or "").split())
        link = attrs.get("href") if tag == "a" else None
        hidden = tag in self.HIDDEN or bool(self.stack and self.stack[-1][2])
        field = None
        if not hidden:
            if self.engine == "google":
                if tag == "h3":
                    link = next((frame[1] for frame in reversed(self.stack) if frame[0] == "a"), None)
                    field = "title"
                elif classes & {"VwiC3b", "IsZvec"}:
                    field = "snippet"
            elif tag == "a" and "result__a" in classes:
                field = "title"
            elif "result__snippet" in classes:
                field = "snippet"
        self.stack.append([tag, link, hidden, field, ""])

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_data(self, data):
        if self.stack and not self.stack[-1][2]:
            for frame in reversed(self.stack):
                if frame[3]:
                    frame[4] = (frame[4] + data)[:1024]
                    break

    def handle_endtag(self, tag):
        if tag in self.VOID:
            return
        index = next((i for i in range(len(self.stack) - 1, -1, -1) if self.stack[i][0] == tag), None)
        if index is None:
            return
        closed = self.stack[index:]
        del self.stack[index:]
        for _, link, _, field, text in reversed(closed):
            text = " ".join(text.split())
            if field == "title":
                self.snippet_target = None
                url = reference(self.engine, link) if link and len(self.records) < self.limit else None
                if url and text:
                    self.records.append({
                        "engine": self.engine,
                        "title": text[:256],
                        "url": url,
                        "snippet": "",
                    })
                    self.snippet_target = self.records[-1]
            elif field == "snippet" and self.snippet_target is not None and text:
                self.snippet_target["snippet"] = text[:512]
                self.snippet_target = None


class CDP:
    def __init__(self, socket):
        self.socket = socket
        self.commands = 0
        self.received = 0
        self.pending = {}
        self.replies = {}
        self.pauses = deque()
        self.sessions = {}
        self.targets = {}
        self.frames = {}
        self.navigation_urls = {}
        self.closing = set()
        self.closing_targets = set()
        self.expected_attachment = None
        self.initializing_pages = set()
        self.initial_frames = {}
        self.initial_blank_seen = set()

    async def send(self, method, params, session=None):
        self.commands += 1
        if self.commands > MAX_MESSAGES:
            raise ProtocolError
        command = {"id": self.commands, "method": method, "params": params}
        if session is not None:
            command["sessionId"] = session
        self.pending[self.commands] = session
        await self.socket.send(json.dumps(command))
        return self.commands

    async def receive(self):
        self.received += 1
        if self.received > MAX_MESSAGES:
            raise ProtocolError
        raw = await self.socket.recv()
        if not isinstance(raw, str):
            raise ProtocolError
        message = json.loads(raw)
        if not isinstance(message, dict):
            raise ProtocolError
        if "id" in message:
            if message.keys() - {"id", "sessionId", "result", "error"}:
                raise ProtocolError
            key = message["id"]
            if (type(key) is not int or key not in self.pending or key in self.replies
                    or message.get("sessionId") != self.pending[key] or "error" in message
                    or not isinstance(message.get("result"), dict)):
                raise ProtocolError
            self.replies[key] = message["result"]
        else:
            if message.keys() - {"method", "params", "sessionId"}:
                raise ProtocolError
            method, params = message.get("method"), message.get("params")
            if not isinstance(method, str) or not isinstance(params, dict):
                raise ProtocolError
            session = message.get("sessionId")
            if method == "Fetch.requestPaused":
                if session not in self.sessions.values():
                    raise ProtocolError
                self.pauses.append((session, params))
            elif method == "Target.attachedToTarget":
                self.attached(params, session)
            elif method == "Target.detachedFromTarget":
                if params.get("sessionId") not in self.closing:
                    raise ProtocolError
            elif method == "Target.targetDestroyed":
                if params.get("targetId") not in self.closing_targets:
                    raise ProtocolError
            elif method.startswith("Target."):
                raise ProtocolError
            elif method == "Page.frameNavigated":
                self.frame_navigated(session, params)
            elif method in {
                "Page.frameStartedNavigating",
                "Page.frameStartedLoading",
                "Page.frameStoppedLoading",
            }:
                self.frame_loading(method, session, params)
            elif (method.startswith(("Page.", "Fetch.", "Inspector."))
                  or method == "Browser.downloadWillBegin"):
                raise ProtocolError
            else:
                raise ProtocolError

    def attached(self, params, session):
        expected = self.expected_attachment
        info = params.get("targetInfo")
        attached_session = params.get("sessionId")
        if (expected is None or session is not None or not isinstance(info, dict)
                or not isinstance(attached_session, str) or not attached_session
                or expected["event_session"] is not None
                or info.get("targetId") != expected["target"]
                or info.get("browserContextId") != expected["context"]
                or info.get("type") != "page" or info.get("url") != "about:blank"
                or params.get("waitingForDebugger") is not False):
            raise ProtocolError
        expected["event_session"] = attached_session

    def frame_navigated(self, session, params):
        frame = params.get("frame")
        if (session not in self.sessions.values() or not isinstance(frame, dict)
                or not isinstance(frame.get("id"), str) or not frame["id"]
                or frame.get("url") != "about:blank" or frame.get("parentId")):
            raise ProtocolError
        if session in self.initializing_pages:
            if session in self.initial_frames:
                raise ProtocolError
            self.initial_frames[session] = frame
            return
        if (self.frames.get(session) != frame.get("id") or session in self.initial_blank_seen):
            raise ProtocolError
        self.initial_blank_seen.add(session)

    def frame_loading(self, method, session, params):
        frame = self.frames.get(session)
        if frame is None or params.get("frameId") != frame or session not in self.navigation_urls:
            raise ProtocolError
        if method == "Page.frameStartedNavigating":
            navigation_types = {"differentDocument", "reload", "reloadBypassingCache"}
            if (params.get("url") != self.navigation_urls[session]
                    or params.get("navigationType") not in navigation_types):
                raise ProtocolError

    async def attach_target(self, target, context):
        if self.expected_attachment is not None:
            raise ProtocolError
        expected = {"target": target, "context": context, "session": None, "event_session": None}
        self.expected_attachment = expected
        try:
            result = await self.call("Target.attachToTarget", {"targetId": target, "flatten": True})
            session = result.get("sessionId")
            if not isinstance(session, str) or not session or session in self.sessions.values():
                raise ProtocolError
            expected["session"] = session
            while expected["event_session"] is None:
                await self.receive()
            if expected["event_session"] != session:
                raise ProtocolError
            return session
        finally:
            if self.expected_attachment is expected:
                self.expected_attachment = None

    async def navigate(self, session, frame, url):
        if self.frames.get(session) != frame:
            raise ProtocolError
        self.navigation_urls[session] = url
        return await self.send("Page.navigate", {"url": url, "frameId": frame}, session)

    async def result(self, command):
        while command not in self.replies:
            await self.receive()
        del self.pending[command]
        return self.replies.pop(command)

    async def call(self, method, params=None, session=None):
        return await self.result(await self.send(method, params or {}, session))

    async def pause(self, navigation, session):
        while not self.pauses:
            if navigation in self.replies:
                raise ProtocolError
            await self.receive()
        origin, pause = self.pauses.popleft()
        if origin != session or navigation in self.replies:
            raise ProtocolError
        return pause

    @asynccontextmanager
    async def context(self):
        context_reply = await self.call(
            "Target.createBrowserContext", {"disposeOnDetach": True}
        )
        context = context_reply["browserContextId"]
        if not isinstance(context, str) or not context or context in self.sessions:
            raise ProtocolError
        try:
            yield context
        finally:
            # A stalled peer must not extend cancellation indefinitely during cleanup.
            if context in self.sessions:
                self.closing.add(self.sessions.pop(context))
            if context in self.targets:
                self.closing_targets.add(self.targets.pop(context))
            async with asyncio.timeout(CLEANUP_SECONDS):
                await self.call("Target.disposeBrowserContext", {"browserContextId": context})


async def setup(cdp, context):
    await cdp.call("Browser.setDownloadBehavior", {"behavior": "deny", "browserContextId": context})
    target_reply = await cdp.call(
        "Target.createTarget", {"url": "about:blank", "browserContextId": context}
    )
    target = target_reply["targetId"]
    if not isinstance(target, str) or not target:
        raise ProtocolError
    cdp.targets[context] = target
    info = (await cdp.call("Target.getTargetInfo", {"targetId": target}))["targetInfo"]
    if (info["targetId"] != target or info.get("browserContextId") != context
            or info["type"] != "page" or info["url"] != "about:blank"):
        raise ProtocolError
    session = await cdp.attach_target(target, context)
    cdp.sessions[context] = session
    # Fetch is the request-event surface; Network.enable would also emit unhandled Network events.
    for method, params in (
        ("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True}),
        ("Page.enable", {}),
        ("Inspector.enable", {}),
        ("Emulation.setScriptExecutionDisabled", {"value": True}),
        ("Network.setBypassServiceWorker", {"bypass": True}),
        ("Network.setCacheDisabled", {"cacheDisabled": True}),
    ):
        if method == "Page.enable":
            cdp.initializing_pages.add(session)
        await cdp.call(method, params, session)
    tree = (await cdp.call("Page.getFrameTree", session=session))["frameTree"]
    if tree.get("childFrames") or tree["frame"]["url"] != "about:blank":
        raise ProtocolError
    frame = tree["frame"]["id"]
    if (not isinstance(frame, str) or not frame
            or session in cdp.initial_frames and cdp.initial_frames[session].get("id") != frame):
        raise ProtocolError
    cdp.frames[session] = frame
    cdp.initializing_pages.discard(session)
    if session in cdp.initial_frames:
        cdp.initial_blank_seen.add(session)
        del cdp.initial_frames[session]
    await cdp.call("Fetch.enable", {
        "patterns": [{"urlPattern": "*", "requestStage": "Request"}], "handleAuthRequests": True,
    }, session)
    if cdp.pauses:
        raise ProtocolError
    conditions = {"latency": 0, "downloadThroughput": -1, "uploadThroughput": -1}
    await cdp.call("Network.emulateNetworkConditions", {**conditions, "offline": True}, session)
    navigation = await cdp.navigate(session, frame, INTERCEPTION_PROBE_URL)
    request_id = await request_pause(cdp, navigation, session, frame, INTERCEPTION_PROBE_URL)
    await reject_document(cdp, navigation, session, frame, request_id)
    await cdp.call("Network.emulateNetworkConditions", {**conditions, "offline": False}, session)
    return session, frame


def validate_pause(paused, frame, url):
    request = paused["request"]
    if (paused["frameId"] != frame or paused["resourceType"] != "Document" or request["url"] != url
            or request["method"] != "GET" or request.get("hasPostData") or "postData" in request
            or "redirectedRequestId" in paused or paused.get("responseErrorReason")):
        raise ProtocolError
    return paused["requestId"]


async def request_pause(cdp, navigation, session, frame, url):
    request = await cdp.pause(navigation, session)
    request_id = validate_pause(request, frame, url)
    if "responseStatusCode" in request or "responseHeaders" in request or cdp.pauses:
        raise ProtocolError
    return request_id


async def reject_document(cdp, navigation, session, frame, request_id):
    await cdp.call("Fetch.failRequest", {"requestId": request_id, "errorReason": "BlockedByClient"}, session)
    completed = await cdp.result(navigation)
    if (completed.get("errorText") != "net::ERR_BLOCKED_BY_CLIENT"
            or completed.get("frameId") != frame or cdp.pauses):
        raise ProtocolError


async def snapshot(cdp, session, frame, engine, query):
    url = search_url(engine, query)
    visited = set()
    for _ in range(MAX_REDIRECTS + 1):
        if url in visited or cdp.pauses:
            raise ProtocolError
        visited.add(url)
        navigation = await cdp.navigate(session, frame, url)
        request_id = await request_pause(cdp, navigation, session, frame, url)
        await cdp.call("Fetch.continueRequest", {"requestId": request_id, "interceptResponse": True}, session)
        response = await cdp.pause(navigation, session)
        if validate_pause(response, frame, url) != request_id or cdp.pauses:
            raise ProtocolError
        code = response["responseStatusCode"]
        headers = response["responseHeaders"]
        body = location = None
        if code in {301, 302, 303, 307, 308}:
            locations = [h["value"] for h in headers if h["name"].lower() == "location"]
            if len(locations) == 1:
                value = locations[0]
                if value.startswith("/") and not value.startswith("//"):
                    value = "https://" + ENGINES[engine][0] + value
                location = value
        elif code == 200:
            types = [h["value"].split(";", 1)[0].strip().lower() for h in headers
                     if h["name"].lower() == "content-type"]
            if types == ["text/html"]:
                value = await cdp.call("Fetch.getResponseBody", {"requestId": request_id}, session)
                if type(value.get("base64Encoded")) is not bool or not isinstance(value.get("body"), str):
                    raise ProtocolError
                body = (base64.b64decode(value["body"], validate=True) if value["base64Encoded"] is True
                        else value["body"].encode("utf-8"))
                if len(body) > BODY_BYTES:
                    raise ProtocolError
        # The renderer receives neither the response nor a Location header. Each
        # approved redirect starts a fresh, independently intercepted navigation.
        await reject_document(cdp, navigation, session, frame, request_id)
        if body is not None:
            return body.decode("utf-8", errors="replace")
        if location is None:
            raise ProtocolError
        url = search_url(engine, query, location)
    raise ProtocolError


async def search(endpoint, query, count):
    from websockets.asyncio.client import connect

    class DirectConnection(connect):
        def process_redirect(self, exc):
            return exc

    validate_endpoint(endpoint)
    async with asyncio.timeout(TIME_SECONDS):
        async with DirectConnection(endpoint, proxy=None, compression=None, max_size=MESSAGE_BYTES,
                                    max_queue=8, ping_interval=None, close_timeout=CLEANUP_SECONDS,
                                    logger=CDP_LOG) as socket:
            cdp = CDP(socket)
            rows = []
            async with AsyncExitStack() as stack:
                targets = []
                for engine in ENGINES:
                    context = await stack.enter_async_context(cdp.context())
                    targets.append((engine, *await setup(cdp, context)))
                for engine, session, frame in targets:
                    html = await snapshot(cdp, session, frame, engine, query)
                    parser = Results(engine, count)
                    parser.feed(html)
                    parser.close()
                    rows.append(parser.records)
            if any(not engine_rows for engine_rows in rows):
                raise ProtocolError
            results = {"untrusted": True, "results": []}
            for rank in range(count):
                for engine_rows in rows:
                    if rank < len(engine_rows):
                        results["results"].append(engine_rows[rank])
                        if len(json.dumps(results).encode("ascii")) > OUTPUT_BYTES:
                            raise ProtocolError
                        if len(results["results"]) == count:
                            return results
            if not results["results"]:
                raise ProtocolError
            return results


def web_search(endpoint, query, count):
    try:
        return asyncio.run(search(endpoint, query, count))
    except Exception:
        # Keep endpoint details, remote errors and raw HTML out of worker evidence.
        raise ValueError(FAILED) from None
