# LocalWorker Obscura search

The built-in LocalWorker offers `web_search` when the trusted operator config sets
`[web_search].enabled = true` and the task declares both `role = "researcher"` and
the JSON boolean `"web_search": true`. The shipped config and omitted task field
default to false. The tool schema, dispatch scope, and LocalWorker dispatch check
all use the same permission predicate.

Use the optional `web-search` extra, pinned to websockets 15.0.1. In a verified
deployment, the trusted config can supply `[web_search].endpoint`. If omitted,
the client reads `OBSCURA_CDP_ENDPOINT`. Use a direct browser WebSocket endpoint
with a path, served as `wss://` or over a trusted private `ws://` transport. Plain `ws://` endpoints
must use a loopback, RFC1918 IPv4, or IPv6 unique-local IP literal; hostnames and public addresses are rejected.
The client rejects URL credentials, query strings, and fragments, and disables
WebSocket redirects and proxy discovery. The tool accepts only `query` and
`num_results`.

## Request lifecycle

- For each engine, create a fresh disposable browser context and an attached
  blank page. No cookies are imported. Deny downloads, configure child targets
  to pause at startup, disable script execution and cache, and bypass service
  workers before enabling wildcard request-stage Fetch interception.
- Before either engine navigation, each target must pause a fixed offline
  loopback probe at request stage. The client aborts the probe and verifies the
  blocked navigation. Missing capabilities, missing pauses and unexpected target,
  frame, authorization or interception events abort the call.
- The event allowlist is scoped to the operation: accept only the `Target.attachedToTarget`
  event that confirms the exact page attachment, one initial `about:blank` root-frame
  navigation, matching root-frame loading signals for a requested URL, and detach or
  destroy events for a context being disposed. `Fetch.requestPaused` is the only
  other accepted event. The client does not call `Network.enable`, so network
  tracking stays disabled while Network commands set cache, service-worker and
  offline controls. Any other CDP event aborts, including unrecognized
  `Target.*`, `Page.*`, `Fetch.*`, `Inspector.*`, `Network.*` and `Browser.*`
  events. The event names and payloads follow the
  [CDP Target](https://chromedevtools.github.io/devtools-protocol/tot/Target/),
  [Page](https://chromedevtools.github.io/devtools-protocol/tot/Page/),
  [Fetch](https://chromedevtools.github.io/devtools-protocol/tot/Fetch/) and
  [Network](https://chromedevtools.github.io/devtools-protocol/tot/Network/) domains.
  Command replies cannot contain event fields. Replies and events reject all
  other unrecognized top-level envelope keys.
- Continue only a request-stage GET for the exact expected document, on its
  original session and root frame, with no request body. Search egress is limited
  to HTTPS `www.google.com/search` and HTTPS `html.duckduckgo.com/html/` or
  `/html`, with exactly one canonically encoded `q` parameter carrying the
  supplied query. Both host and path checks are exact.
- Each approved request also pauses at response stage. The client reads a
  successful HTML response into a bounded snapshot and aborts the browser
  navigation. Redirect responses are aborted before their Location can reach
  the page. A same-engine Location that passes the allowlist gets a fresh
  navigation and its own request-stage check. Unexpected requests stay paused
  until context disposal.
- Python extracts the result cards and alternates Google and DuckDuckGo by rank.
  Records contain engine, title, URL and snippet and carry an untrusted marker
  on the response. HTTP(S) result URLs are passive references. The client can
  decode a destination embedded in an engine link locally.

## Limits and failure behavior

| Surface | Limit |
| --- | --- |
| Query | 256 Unicode characters and 1,024 UTF-8 bytes |
| Result count | 1–10 total, default 10 |
| Record fields | Title 256, URL 2,048, snippet 512 characters |
| Serialized result | 32 KiB using ASCII-escaped JSON |
| Protocol and snapshots | 1 MiB per inbound WebSocket message, 512 KiB per decoded HTML snapshot, 256 commands and 256 received messages |
| Redirects | Two hops per engine, with repeated destinations rejected |
| Time | 15-second I/O deadline with a bounded WebSocket close |
| Tool calls | Three admitted calls per worker attempt, checkpointed before connecting |

Invalid arguments, denied consent and exhausted budgets produce fixed tool
errors before connecting. Transport and protocol errors, overflow, detach,
challenge pages without recognized result cards and empty results produce `web_search_failed`. Contexts
are disposed on return or error, with dispose-on-detach as the service fallback.
Each engine must yield at least one recognized result. A page without recognized
cards, including a challenge page, fails the whole search rather than returning
partial results from the other engine.
Generated tool events and action-journal records omit argument contents. Query
and result content may appear in the worker's conversation checkpoint and should
be treated as untrusted.

## Deployment prerequisites and validation

The fixtures exercise the production WebSocket client against a synthetic
loopback peer. They demonstrate client-side enforcement, including a failed
interception probe, redirect handling and cleanup. Live enablement requires a
separate operator gate. Verify the actual service build against the full CDP
sequence and enforce deployment-level egress for only the two HTTPS engine
origins. The service must prove that request interception happens before
transport, that response bodies and redirects stay withheld, that target startup
and disconnection fail closed, and that background traffic, speculative loads,
early hints, downloads, auth, and subordinate targets cannot bypass the policy.
Verify DNS and TLS at the service boundary and run the browser in an isolated
environment. The offline probe exercises the top-level request path, so the
service contract and isolation remain prerequisites.

The protocol and product behavior are informed by the
[committed Obscura research](../../research/obscura-web-search/synthesis.md)
at `a4bf80c95c7e63fa7426e9a6c1399c1ee3c8b499`, including the
[Pi extension by kugimiya](https://github.com/kugimiya/dotfiles-opencode/blob/2e3feb954e1d22071719e1b41e50f0750a57bc60/pi/agent/extensions/obscura-web/index.ts).
The pinned tree and extension manifest supplied no upstream license for the
extension. Vanguard's adapter is an independent implementation.

## Implementer checks

The task was checked as a working-tree diff on base
`a4bf80c95c7e63fa7426e9a6c1399c1ee3c8b499`. The external controller owns the
reviewed commit and independent acceptance. The table records wall times in
seconds. Python was the available portable CPython 3.12.10, with the existing
project test packages and cached websockets 15.0.1 on its import path.

| Check | Seconds | Outcome |
| --- | ---: | --- |
| `python -m pytest -q tests/test_obscura_search.py` | 0.89 | 13 passed |
| `python -m pytest -q tests/test_localworker_web_search.py` | 2.13 | 25 passed |
| `python -m pytest -q tests/test_agents.py` | 4.36 | 15 passed |
| `python -m pytest -q tests/test_contracts.py` | 1.99 | 16 passed |
| `python -m pytest -q tests/test_cli_headless.py` | 2.18 | 3 passed |
| `python -m pytest -q tests/test_localworker_code_search.py` | 4.30 | 52 passed, 1 skipped, 1 setup failure |
| `python -m pytest -q tests/test_localworker_code_search.py -k 'not test_hardlinked_file_is_not_read'` | 4.19 | 52 passed, 1 skipped, 1 deselected |
| `python -m ruff check src tests tools` | 1.33 | Passed |
| `uv lock --check --offline` | 1.61 | Passed |
| `git diff --check` | 1.32 | Passed |

The hardlink test stopped at `os.link` with Windows error 5. Creating a hardlink
to an ordinary temporary file failed with the same error. Acceptance still
requires the exact full module check in a hardlink-capable environment.

The supplemental control-plane policy evidence module passed 10 tests in
49.11 seconds. The envelope module ran in 51.11 seconds with 14 passes and one
fixture failure caused by the absent default Codex executable. That test passed
in 7.92 seconds when its in-process fixture default was set to the local
profile, retaining its original synthetic worker and route assertions.
