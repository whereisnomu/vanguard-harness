# LocalWorker Obscura search acceptance

**Current disposition: offline feature checks pass; live enablement remains
blocked.** The independent review below assessed implementation commit
`686304d02c9f1cb84f320247bd2bf2a88e71ae0d` and found missing synthetic cases for
subordinate targets and browser-originated requests. Controller follow-up added
those cases and model-turn/run-envelope coverage in
`fb8e6e5053e62428300f88753972d5d482e92c4e`; see the supplemental checks below.
The existing full code-search module still has a Windows hardlink setup failure.
Keep live search disabled. This record supplies no authorization for live contact,
installation, enablement, push or publication.

## Reviewed revision

Reviewed integration HEAD `686304d02c9f1cb84f320247bd2bf2a88e71ae0d`, which
integrates implementation `126a774802ad65cfdde7e88ac64f68f6d4372620`.
Both required ancestors passed the Git checks below. The diff from the research
pin leaves `research/obscura-web-search/` intact and adds no changes to the
Codex or Hermes adapters. The excluded stub `f7beef0ad523` did not resolve to a
local object. Review used the local run specification and committed protocol
evidence. [Pinned research synthesis](../../research/obscura-web-search/synthesis.md)

## Review findings

- The CLI constructs the LocalWorker through `worker_for`. The shipped config
  defaults to disabled. The tool schema, run-envelope allowlist, scope check
  and dispatch use the same three gates: exact operator boolean opt-in,
  researcher role and exact task boolean consent. The configured endpoint takes
  precedence over the environment fallback when present. Tool arguments are
  limited to query and result count, and admitted calls are budgeted before I/O.
- The production adapter connects directly with the optional, locked
  `websockets==15.0.1` dependency. The import is deferred until the tool runs.
  URL credentials, WebSocket redirects and proxy discovery are disabled or
  rejected. Two disposable contexts start on blank pages with no cookie import.
  Cleanup calls dispose on both success and failure, with dispose-on-detach
  requested as a service fallback.
- Both contexts must pass the offline request interception probe before engine
  navigation. The adapter only continues the expected request-stage GET on the
  selected session and root frame. It requests a response-stage pause, reads
  bounded HTML, then fails the document before the response reaches the page.
  A validated redirect starts a fresh intercepted navigation. Scripts, cache
  and downloads are disabled, service workers are bypassed, related-target
  auto-attach requests startup pause, and unexpected frame and target events
  abort the call. These controls rely on the service honoring the CDP commands.
- Results are source-labelled and marked untrusted. HTTP(S) references are parsed
  locally and never navigated. Query, result count, fields, serialized output,
  message/body size and protocol time are bounded. Invalid inputs and adapter
  failures map to fixed errors. Tool event arguments omit search inputs. Query
  and results can still appear in conversation checkpoints, as documented.
  [Operator documentation](localworker-obscura-search.md)
- The protocol fixture calls `worker_for` and uses the real WebSocket client
  against a loopback peer. Its transport ledger records `Fetch.continueRequest`.
  It shows exactly two engine requests on success, and no continuation when
  Fetch setup fails, the offline probe does not pause, target context ownership
  is wrong, or the paused document URL is unexpected. Denied redirects show
  the first allowed request with zero downstream requests. The permitted
  DuckDuckGo redirect shows a fresh navigation and continuation. Result URLs
  never appear in the ledger. Separate LocalWorker fixtures exercise all eight
  gate combinations and malformed or exhausted calls before adapter entry.
- **Resolved fixture coverage gaps from `686304d0`.** The supplemental peer
  injects a browser-originated image request both before and after the probe
  document pause and emits `Target.attachedToTarget` while auto-attach is being
  configured. Each case asserts there are zero `Fetch.continueRequest` commands,
  zero engine requests and context disposal. Another fixture drives a synthetic
  model turn through the LocalWorker schema and `worker_for` into the production
  adapter. A separate run-envelope matrix checks all eight combinations of the
  operator boolean, researcher role and task boolean. These checks cover the
  client and policy paths; they still do not prove the deployed service's CDP
  behavior or egress policy.

## Independent commands

Each command ran separately and completed under 120 seconds. Durations are
observed wall-clock seconds, including shell overhead except the stopwatch
measurement for the full code-search command. In the exact argv below,
`{python}` denotes this existing CPython 3.12.10 executable:

```text
C:/Users/admin/Desktop/projects/vanguard-harness-outcomes-2026/.vanguard/toolchains/harness-outcomes-2026/python/cpython-3.12.10-windows-x86_64-none/python.exe
```

The Python checks used the existing project site-packages and an already
extracted websockets 15.0.1 cache entry on `PYTHONPATH`. Bytecode and test/lint
caches were disabled. No dependencies were installed. The initial seven Python
commands with the main project's `.venv/Scripts/python.exe` all exited 1 in
0.18–0.22 seconds before running because its Windows Store base interpreter
could not start. The alternate interpreter loaded the existing dependencies,
and the exact check arguments were rerun as follows.

| Exact argv | Seconds | Exit | Observed result |
| --- | ---: | ---: | --- |
| `{python} -m pytest -q tests/test_obscura_search.py` | 2.529 | 0 | 13 passed |
| `{python} -m pytest -q tests/test_localworker_web_search.py` | 2.264 | 0 | 25 passed |
| `{python} -m pytest -q tests/test_agents.py` | 4.868 | 0 | 15 passed |
| `{python} -m pytest -q tests/test_contracts.py` | 1.803 | 0 | 16 passed |
| `{python} -m pytest -q tests/test_cli_headless.py` | 2.057 | 0 | 3 passed |
| `{python} -m pytest -q tests/test_localworker_code_search.py` | 2.764 | 1 | 52 passed, 1 skipped, 1 failed at fixture setup |
| `{python} -m ruff check src tests tools` | 1.089 | 0 | All checks passed |
| `uv lock --check --offline` | 0.602 | 0 | Resolved 43 packages offline |
| `git diff --check` | 0.381 | 0 | No whitespace errors reported |
| `git merge-base --is-ancestor c156445 HEAD` | 0.230 | 0 | Confirmed |
| `git merge-base --is-ancestor a4bf80c95c7e63fa7426e9a6c1399c1ee3c8b499 HEAD` | 0.237 | 0 | Confirmed |

## Post-review controller verification

The supplemental test commit is `fb8e6e5053e62428300f88753972d5d482e92c4e`.
Checks used the portable CPython 3.12.10 already present in the project toolchain,
the existing project test packages and a cached websockets 15.0.1 package on
`PYTHONPATH`. No package was installed and no real CDP endpoint or search engine
was contacted.

| Exact argv | Seconds | Exit | Observed result |
| --- | ---: | ---: | --- |
| `{python} -m pytest -q tests/test_obscura_search.py` | 0.59 | 0 | 17 passed |
| `{python} -m pytest -q tests/test_localworker_web_search.py` | 0.71 | 0 | 33 passed |
| `{python} -m pytest -q tests/test_agents.py` | 2.22 | 0 | 15 passed |
| `{python} -m pytest -q tests/test_contracts.py` | 0.04 | 0 | 16 passed |
| `{python} -m pytest -q tests/test_cli_headless.py` | 0.49 | 0 | 3 passed |
| `{python} -m pytest -q tests/test_runner.py` | 128.81 | 0 | 22 passed |
| `{python} -m pytest -q tests/test_control_plane_policy_evidence.py` | 46.29 | 0 | 10 passed |
| `{python} -m pytest -q tests/test_control_plane_envelope.py` | 48.22 | 1 | 14 passed; one existing test could not find `.tools/codex/.../codex.exe` |
| `{python} -m pytest -q tests/test_localworker_code_search.py -k 'not test_hardlinked_file_is_not_read'` | 1.17 | 0 | 53 passed, 1 deselected |
| `{python} -m ruff check src tests tools` | 0.36 | 0 | All checks passed |
| `uv lock --check --offline` | 0.44 | 0 | Resolved 43 packages |
| `git diff --cached --check` | 0.31 | 0 | No whitespace errors reported |

The `{python}` commands above used the portable interpreter declared in the
independent command table. The unfiltered code-search module remains blocked by
`test_hardlinked_file_is_not_read`: this Windows environment denies `os.link`
with error 5 before its behavior assertion. The run-envelope module's one
failure is likewise environment setup: the bundled Codex executable is absent.
The new eight-case envelope permission matrix passed in the LocalWorker web
search suite.

`test_hardlinked_file_is_not_read` failed at `os.link` with Windows error 5,
before reaching the behavior assertion. An independent `os.link` probe on an
ordinary temporary file also exited 1 with Windows error 5 (0.139 s). This
supports an environment limitation over a code-search regression. The
supplemental `{python} -m pytest -q tests/test_localworker_code_search.py -k 'not test_hardlinked_file_is_not_read'`
exited 0 in 2.590 seconds with 52 passed, 1 skipped and 1 deselected. The full
module still requires a passing run in a hardlink-capable environment.

## Publication branch follow-up

The final review added two fail-closed checks: plaintext CDP endpoints must be
loopback, RFC1918 IPv4 or IPv6 unique-local IP literals; and the durable action
journal redacts `web_search` arguments while the worker conversation checkpoint
continues to preserve the tool call needed for model context. Synthetic checks
cover public IP and hostname rejection before connect, accepted WSS/private
endpoints, journal redaction, serialized-output overflow and a challenge page on
either engine without recognized result cards.

The follow-up focused check run was:

```text
python -m pytest -q tests/test_obscura_search.py tests/test_localworker_web_search.py tests/test_agents.py tests/test_contracts.py tests/test_reframe.py tests/test_cli_headless.py
121 passed
```

Static lint, offline lock resolution and whitespace checks were repeated before
publication. This PR publication is authorized separately by the user; the
deployed CDP service remains unverified and web search stays disabled by default.

## Event fail-closed review follow-up (2026-12-12)

The final spec review found that unlisted CDP events could pass through
`CDP.receive()`. The client now accepts only the attachment event that matches
its explicit target and browser context, one initial blank root frame,
root-frame loading signals for the exact requested navigation,
detach/destroy events for a context being disposed, and `Fetch.requestPaused`.
Network event tracking is no longer enabled. The synthetic peer covers the
expected attachment, blank-frame, navigation and cleanup events, then injects
`Page.frameDetached`, `Fetch.authRequired`, `Target.targetDestroyed`, an
unrecognized `Network.*` event, `Browser.downloadProgress`, and a malformed
`Page.frameNavigated` event without a session or frame id to confirm each fails
before any engine request is continued. A separate fixture combines a valid
command reply with event fields; the adapter rejects it before attaching a page
target or starting search traffic. The peer confirms that the created browser
context requested `disposeOnDetach`; it does not simulate the service's
disconnect cleanup behavior.
A valid `Target.attachedToTarget` event with an additional top-level field was
then rejected too. This test returned search results against `c9fb9b8` before
the event-envelope allowlist was added.

The endpoint rejection checks now exercise LocalWorker's `web_search` dispatch
contract and assert that neither a public-IP nor hostname plaintext endpoint
attempts a connection. Direct tests of the internal `search()` and
`validate_endpoint()` helpers were removed.

The two unrecognized Network/Browser event cases failed against pre-fix commit
`b51f1cd`, and the mixed reply/event case failed against `46f165b`, reproducing
both fallthroughs. The added event-envelope case returned results against
`c9fb9b8`, before the allowlist. After the protocol envelope checks, focused
verification on the updated contract and integration suite passed:

```text
python -m pytest -q tests/test_obscura_search.py tests/test_localworker_web_search.py tests/test_agents.py tests/test_contracts.py tests/test_reframe.py tests/test_cli_headless.py
126 passed
```

The peer remains synthetic; these results do not establish the behavior of the
deployed Obscura service. The feature remains disabled by default.

## Pending human gates

The fixture peer does not establish deployed CDP compatibility, true request
interception before transport, renderer withholding for responses and redirects,
or fail-closed behavior on subordinate targets and disconnection. The offline
probe exercises only the top-level path. Live layouts, result quality,
deployment authentication and required DNS/TLS behavior remain unverified.
Before any live enablement, the operator must separately approve verification
of the exact deployed build and its full interception contract, isolation and
egress restricted to the two authorized HTTPS origins. That verification must
cover background requests, speculation and early hints, auth, downloads and
subordinate targets. Publishing this disabled-by-default adapter does not enable
search against the live service.
