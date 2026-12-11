# Obscura search contract

The pinned dotfiles establish a Pi browser automation flow for Google and DuckDuckGo.
The operator deployment's pre-transport enforcement remains unverified. Keep live
LocalWorker search disabled until the operator supplies a verifiable version and
enforcement contract. Public Obscura v0.2.6 documents a mechanism worth evaluating.
[C-002] [C-004] [C-012] [C-017]

## Pinned search behavior

Pi accepts `query` and optional `num_results` (1–50, default 10). It opens each
engine's homepage in a separate tab, submits the query through the search box and
reads the result cards from the DOM. Results carry title, URL, snippet and engine.
Pi alternates by rank, Google first, preserves cross-engine duplicates and returns
available results when one engine fails or presents a challenge. No results produce
an error. Pi caps formatted text, while structured details retain the records and
truncation can spill the original text to a temporary file. The pinned source
verifies this client behavior by inspection. Live page layouts and wire responses
remain untested. [C-001] [C-002] [C-003] [C-016]

The browser search checks for challenge pages after navigation. Google redirect
resolution adds separate client-side requests for opaque result links. The
extension's separate arbitrary fetch tool uses request interception to add a
header and continues the requests (S-002, L321–355 and L406–418). These paths
provide no search-only outbound policy. [C-004] [C-005]

## Configuration, service and license

The Pi extension uses Puppeteer over the configured browser WebSocket and reads
`OBSCURA_CDP_ENDPOINT`. It includes a private fallback, a service-start path and a
Firefox cookie synchronization helper. Pi settings contain general preferences.
The root OpenCode configuration describes a separate disabled, commented local
Node MCP adapter with `OBSCURA_CDP_WS`, `OBSCURA_CDP_TOKEN` and
`OBSCURA_SEARCH_WAIT_MS`. These settings describe different client boundaries.
Private addresses, paths and credential material are omitted. [C-006] [C-007]
[C-008] [C-009]

GitHub returned a complete recursive snapshot at
`2e3feb954e1d22071719e1b41e50f0750a57bc60`. It includes the Pi client but contains
no implementation of the daemon, local MCP adapter or cookie helper. The tree
has no license file and the extension manifest has no license declaration. The
Apache 2.0 statement in the public engine repository applies to that engine.
Treat the pinned extension as behavioral evidence and implement Vanguard's
integration independently. [C-010] [C-011] [C-015]

## Pre-transport navigation

Public Obscura v0.2.6 documents interception of main-document requests before
transport. The public CDP guide describes aborting requests by URL. The generic
MCP tool list describes browser navigation and post-request diagnostics but
supplies no documented search-specific policy hook. The configured service's
version, protocol, authentication, redirect handling and interception coverage
are unknown. A connection, a successful interception setup response or a final
URL check alone would leave the before-transport guarantee unproven. No service
endpoint was contacted. [C-012] [C-013] [C-014] [C-017] [C-018]

## Independent Vanguard design

- Expose only `web_search` through the built-in LocalWorker's existing tool schema,
  scope and dispatch-policy path. Require explicit selection for the research task
  and a trusted operator opt-in. Reject unknown arguments, invalid query or count,
  disabled calls and exhausted budgets before network I/O.
- Resolve connection settings only from trusted operator configuration or
  `OBSCURA_CDP_ENDPOINT`. Use a service-managed isolated browser context with
  credentials and cookies held by the service. Require the exact deployed
  version and a documented enforcement contract before the first navigation.
  Permit only fixed HTTPS search-flow destinations and explicitly needed requests.
  Enforce policy before sending the initial navigation, each redirect and
  subsequent browser-originated requests. Default-deny unknown destinations and
  page mechanisms, including frames and new targets, that lack verified coverage.
  A search-only service operation with a demonstrable egress policy could provide
  the same boundary. Its wire format remains open.
- As proposed fixture limits, use a 256-character and 1,024-byte query cap,
  1–10 results, 256-character titles, 2,048-character URLs and 512-character
  snippets, at most 32 KiB of serialized results, a 256 KiB service-message cap
  and a 15-second total deadline. Budget three calls per attempt and six per task
  across attempts. These values are design proposals, with the final values owned
  by the implementation task.
- Return only bounded structured engine, title, URL and snippet fields as
  untrusted tool data. Parse URLs locally and treat them as passive references.
  Use fixed failure codes without raw service payloads. Keep service traffic and
  origins separate from worker acceptance evidence. The controller still owns
  verification. Exercise denied transitions and zero downstream requests with
  synthetic fixtures. A fake service verifies harness behavior, while deployment
  enablement requires independent evidence for the actual service contract.
