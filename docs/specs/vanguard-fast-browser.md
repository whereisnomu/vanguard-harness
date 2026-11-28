# Vanguard fast browser

Codex workers can opt in to one stdio MCP server per selected local web development or QA task. The
worker retains ChatGPT CLI authentication and its existing sandbox. Approval is scoped to the single
`browser_batch` MCP tool through invocation-only Codex configuration; ordinary Codex invocations retain
their current command line and configuration.

## Session contract

Start the server with Node.js 20 or newer and the absolute path to
`integrations/fast-browser/server.cjs`. The coordinator prepares the local package with
`npm ci --prefix integrations/fast-browser --ignore-scripts` and provides installed Microsoft Edge
and an interactive desktop. The lock pins the dependency-free `playwright-core@1.65.1` tarball and its
SHA-512 integrity. Its package manifest and declarations were checked against the cached archive.
The adapter uses its persistent Chromium context, context routing and locator accessibility snapshot
APIs. The browser channel is `msedge`, with Chromium sandboxing enabled.

MCP uses UTF-8 newline-delimited JSON-RPC on stdin and stdout. The server handles `initialize`, the
initialized notification, `ping`, `tools/list` and `tools/call`. The single tool is `browser_batch`.
The list response is the machine-readable schema for the current slice. Each request frame is limited
to 64 KiB. An oversized frame is discarded through the next newline. The server reports errors without
writing diagnostic text to protocol stdout.

The session slice accepts `{"actions":[{"action":"inspect"}]}` with 1–16 actions and no extra fields.
The first valid call lazily opens a headed browser with an owned temporary profile. Calls reuse that
context and tab. The tool returns one MCP text content item containing JSON with ordered `steps`
(each with `action` and `ms`), `totalMs`, the final `snapshot` (up to 8,192 UTF-16 code units), and
`snapshotTruncated`. Total time includes lazy startup. Inspection waits up to 500 ms per step.
A failed inspection returns `failedIndex` (zero-based), completed steps and an error. Startup failures
return an actionable MCP tool error. No screenshot is produced in this slice.

Normal MCP shutdown closes stdin. Parent cancellation must close its writing end of the pipe, including
on Windows. POSIX SIGINT and SIGTERM also initiate cleanup. The server awaits context close before
removing its owned profile. Uncatchable termination of the MCP server itself, including a forced
Windows process-tree kill, cannot run its cleanup handler. The worker integration must preserve the
graceful pipe-close path.

## Origin and batch requirements for dependent tasks

Live navigation stays disabled at the session gate. Once enabled, explicit top-level navigation may
select an HTTP(S) development origin on `localhost`, `127.0.0.1`, or `[::1]`. Redirects, subresources
and alternate request paths must be confined to the exact scheme, host and port before any connection.
A subsequent explicit navigation may select a different permitted origin. Unsupported request paths
must fail closed, including service workers, WebSockets, popups and downloads unless explicitly secured.

The completed tool supports ordered navigate, inspect, role-and-name click, label-or-placeholder fill,
select, check, bounded wait for text or URL, and explicitly requested screenshots. Locators must match
uniquely at action time. A failed action stops the batch at its index. Normal output includes compact
step results, per-step and total milliseconds and an accessibility snapshot when requested or at batch
end. Raw HTML and screenshots are absent from default results.

Native desktop automation, remote sites, arbitrary script execution, global configuration changes,
external publishing and unsupported speed claims are out of scope. Visual CUA remains the fallback
for native apps, canvas and controls absent from the accessibility tree.

## Acceptance

- Session gate runs the stdio contract tests in `tests/test_fast_browser_mcp.py`. Verify initialization,
  one-tool discovery, input limits, launch failure recovery, lazy headed startup, reuse, normal EOF and
  parent cancellation. The default tests use a process-backed adapter fixture to verify cleanup.
  Set `VANGUARD_TEST_HEADED_EDGE=1` for the same suite to verify startup and cleanup with installed Edge.
- Origin and accessible batch gates use disposable loopback fixtures. Verify blocked server hit counts,
  bounded action behavior, unique locators, failure ordering, timings and observation limits.
- Worker integration gate verifies task-specific opt-in, unchanged ordinary invocations, retained
  authentication and sandbox settings, and project-local setup and diagnostics.
- Release gate requires independent review and a reproducible benchmark with equivalent headed-browser
  trials. Report success, latency, round trips and observations. Describe the screenshot baseline as a
  controlled fixture route unless the same model and default tool route were measured end to end.

## Session verification

The five process-backed contract tests passed. In the managed Windows worker, the opt-in Edge
check launched Edge but did not establish a DevTools pipe connection. Playwright logged the start of
graceful close at its 10-second launch deadline and did not finish before the smoke test's
25-second deadline. The same result occurred with a shorter profile path. The real-browser gate
remains open for startup, bounded failure handling, and browser process and profile cleanup.
