# LocalWorker Obscura search acceptance

**Disposition: blocked.** The protocol and permission fixtures passed. The full
code-search check failed during hardlink fixture setup, and the synthetic peer
does not exercise subordinate-target or browser-originated request denial.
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
- **Coverage blocker.** The unexpected-URL case substitutes the main document
  pause. The peer does not emit a subordinate-frame or new-target event, or a
  browser-originated subresource pause. The test evidence therefore establishes
  zero downstream continuations for the tested document and setup cases.
  Additional synthetic coverage is needed to demonstrate this for those
  browser-originated cases. The CLI constructor and production adapter are
  exercised together at direct dispatch, while schema exposure is tested via
  the worker loop. The headless CLI regression tests do not drive a full
  search-enabled model turn through the run envelope and into the peer.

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

`test_hardlinked_file_is_not_read` failed at `os.link` with Windows error 5,
before reaching the behavior assertion. An independent `os.link` probe on an
ordinary temporary file also exited 1 with Windows error 5 (0.139 s). This
supports an environment limitation over a code-search regression. The
supplemental `{python} -m pytest -q tests/test_localworker_code_search.py -k 'not test_hardlinked_file_is_not_read'`
exited 0 in 2.590 seconds with 52 passed, 1 skipped and 1 deselected. The full
module still requires a passing run in a hardlink-capable environment.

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
subordinate targets. Remote release requires separate human approval.
