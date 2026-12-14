# Vanguard 0.11.0 release handoff

## Independent Analyzer scan-boundary review

**Disposition: blocked pending Analyzer correction and independent re-review.** The focused
suite was green; it does not establish the entire read boundary. This review is not the
human security gate, release approval, or permission to publish.

Reviewed clean worker HEAD `0082225e97301edd28b0f57c760589b087832620` on
`vanguard/014afaf87c53/scan-review-1`. This differs from the requested launch baseline
`51701a540aabf64816a5221c5a755f52e5656165` on `codex/vanguard-ai-analyzer-2026`: the assigned
worker already includes the Analyzer dependency (`56f92b8d`, merged at `0082225e`) and the
accepted `51701a5` and `85b11d1` history. No branch switch, reset, or commit was performed.

Contracts: [Analyzer v1](specs/vanguard-ai-analyzer-v1.md) (especially AC-06–09) and
[AgentOS per-request context v1](specs/agentos-prompt-context-v1.md) (separate capsule and
adapter boundaries, and fixture-only acceptance). The Analyzer does not get the capsule's
permission to read `.vanguard/runs`, nor the adapters' permission to invoke a child process.

### Observed fixture result

From the assigned Windows worktree, ran only the supplied acceptance check, using its
`tmp_path` roots:

```text
C:\Users\admin\Desktop\projects\vanguard-harness\.venv\Scripts\pythonw.exe -B -m pytest -p no:cacheprovider -q tests/test_analyzer.py
............                                                             [100%]
12 passed in 1.41s
```

Exit code `0`, no skips. No real project was analyzed and no live clients, permissions,
credentials, or publication surfaces were exercised. This records the focused run only;
it does not record full-suite, Ruff, or offline research results.

### Findings and coverage

- **Root and isolation:** `src/vanguard/cli.py:263–272,421–453` passes the required `--repo`
  unchanged to the Analyzer and returns before config resolution or context/adapter dispatch.
  `src/vanguard/prompt_context.py:36–55` validates syntax and rejects Windows non-local drive
  types; `src/vanguard/analyzer.py:388–406` applies private/home guards and pins ancestry.
  `tests/test_analyzer.py:110–139,142–214` verifies the explicit empty root does not search
  its parent, rejected roots produce no path disclosure, and unrelated config is not loaded.
- **Allowlist and prohibited opens — blocking, static finding (AC-08):** Root probes use
  fixed names; recursion starts only at `.agents/skills`, `docs`, `src`, and `tests`
  (`src/vanguard/analyzer.py:45–81,294–369`). In the tree walker, an ineligible suffix
  does not prevent `_entry_info` from running before the directory/file split. For example,
  the existing forbidden fixture `docs/key.pem` passes the name filters and, on Windows,
  reaches `windows_handle` / `CreateFileW` with `FILE_READ_ATTRIBUTES` before its suffix
  rules it out (`src/vanguard/analyzer.py:201–204,238–243,294–324`;
  `src/vanguard/code_search.py:78–105`). This is a metadata handle, not a content read,
  but AC-08 requires credential-like files not to be opened. The passing fixture watches
  `analyzer.file_handle` and Python `os.open`, neither of which intercepts that metadata
  handle (`tests/test_analyzer.py:152–159,166–209`). Route to Analyzer: enforce the exclusion
  before a prohibited open and assert it at the Windows metadata-open boundary using the
  existing synthetic fixture. Preserve fail-closed directory/reparse classification.
- **Links and path replacement — gate not established (AC-07):** Windows uses
  `OPEN_REPARSE_POINT`, checks the opened object's attributes and name, and denies delete
  sharing while handles are open. POSIX uses parent-relative no-follow opens; the shared
  helpers compare directory identity and file fingerprints before reading, and the scanner
  checks the file fingerprint again after reading (`src/vanguard/code_search.py:78–180`;
  `src/vanguard/analyzer.py:257–279,388–406`). The Windows run covered real symlinks, junctions,
  and a hardlink; the opaque-reparse case injects a synthetic `lstat` result and does not
  exercise a real non-name-surrogate tag in the native API
  (`tests/test_analyzer.py:330–413`). The short-read test (`:217–260`) is not a path swap.
  No supplied case establishes fail-closed behavior for file or ancestor replacement during
  scanning. In particular, Windows ancestor handles allow write sharing and child opens use
  pathnames; denying delete sharing by itself does not establish resistance to in-place
  reparse changes. POSIX descriptor pinning preserves the opened object, not its continued
  membership under the original pathname if it is moved. Route to Analyzer to establish the
  containment guarantees with controlled fixture checks and correct any violation before
  re-review. POSIX runtime behavior, same-device mount aliases, case-insensitive POSIX home
  aliases (the home check is lexical), and native opaque-reparse behavior remain unverified.
- **Budgets and omissions:** The scanner caps file candidates, file bytes, total bytes,
  entries, depth, and path length and reports aggregate reasons (`src/vanguard/analyzer.py:35–43,
  252–292,294–380`). `tests/test_analyzer.py:33–84,217–305,377–397` checks the published limits,
  oversize rejection before the content opener, a deterministic 1,000-file cutoff, reduced
  byte/entry limits, and budget accounting for a synthetic reparse candidate. The reduced
  byte-limit test does not exercise a full 10 MiB read; the suite does not hit the actual
  depth or path-length caps.
- **Disclosure and side effects:** The rubric only receives the in-memory scan, and the
  renderers receive the shared report. Locators are bounded, portable relative paths with
  line, rule, and digest; omissions contain aggregate counts, not rejected filenames or raw
  exceptions (`src/vanguard/analyzer.py:294–303,373–381,409–479,486–513`). Fixtures check
  deterministic JSON/Markdown, locator parity, non-disclosure of source/canaries and unsafe
  names, and simulated error sanitization (`tests/test_analyzer.py:33–84,202–214,217–260,
  308–327`). The side-effect fixture denies common Python write, network, subprocess,
  config/Git and worker paths and compares fixture file bytes (`:142–214`). This supports
  the reviewed code path, not an OS-level trace or a cold-start audit. Report digests,
  permitted filenames and signal locations are still project metadata; review before sharing.

### Gate for the controller

Return the blocking open-boundary finding and replacement coverage gap to the Analyzer
slice. Require a corrected candidate, focused regression evidence on temporary roots, and
independent re-review before integration. Bind final acceptance evidence to the exact
candidate; keep Windows/POSIX and real-versus-simulated coverage explicit. Human security
approval remains separate. Nothing here proves live client invocation, grants client trust,
or authorizes installation, activation, permission changes, or publication.
