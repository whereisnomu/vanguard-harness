# Fast browser local setup

The coordinator needs Node.js 20 or newer, installed Microsoft Edge and an interactive desktop.
From the repository root, run `npm ci --prefix integrations/fast-browser --ignore-scripts`.
The checked-in lockfile pins `playwright-core` to 1.65.1. Start the task's stdio server with
`node integrations/fast-browser/server.cjs`.

`browser_batch` accepts explicit `navigate` actions with HTTP(S) URLs on
`localhost`, `127.0.0.1`, or `[::1]`. The loopback proxy matches the selected scheme, host and
effective port before opening an upstream connection. It resolves `localhost` exclusively to
loopback addresses. HTTPS uses the browser's normal certificate validation.

Send up to 16 actions per call. Discover the exact fields with MCP `tools/list`.

| Action | Fields |
| --- | --- |
| `navigate` | `url` |
| `inspect` | Captures the current accessibility snapshot in the step |
| `click` | Accessible `role` and exact `name` |
| `fill` | Exact `label` or `placeholder`, and `value` |
| `select` | Exact `label`, and option `value` |
| `check` | Exact `label` |
| `wait` | Exact visible `text` or exact loopback `url`, optional `timeoutMs` (1–5,000, default 1,500) |
| `keyboard` | Presses `Tab`, `Shift+Tab`, `Enter`, `Space`, arrow keys, or `Escape` |
| `viewport` | Sets a bounded viewport (width 320–2560, height 240–1600) |
| `screenshot` | Captures a viewport image as an MCP image item; `format` is `jpeg` or `png`, default `jpeg` |

Each successful batch ends with an accessibility snapshot. Each snapshot is capped at 8,192 UTF-16
code units and indicates truncation. A failed step returns its zero-based index and ends the batch.
The text result includes elapsed milliseconds for each completed step and the batch. A screenshot
step's `imageIndex` indexes the image items following the text result. The total base64 image budget
is 350,000 characters per batch. Calls reuse the same tab. Controller UI acceptance may persist
returned image bytes and safe DOM observations as run artifacts, bound to the controller criterion
and candidate revision. The browser worker returns evidence through MCP and has no filesystem-write action.

Run the stdio and disposable loopback tests with
`python -m pytest -q tests/test_fast_browser_mcp.py tests/test_fast_browser_origin.py tests/test_fast_browser_batch.py`.
Set `VANGUARD_TEST_HEADED_EDGE=1` to include browser startup, cleanup, alternate request paths and the accessible form workflow
on the coordinator's interactive desktop. The proxy tests require local TCP connections.
