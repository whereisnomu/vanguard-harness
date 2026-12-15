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

## Controller correction review — 2026-12-15

**Disposition: accepted by the controller for the 0.11.0 release candidate. This is not an independent reviewer disposition.** The earlier independent blocking review remains historical and unmodified. Hermes was unable to provide another reviewer: its safety filter refused the traversal-correction task as possible cybersecurity risk. The rejected worker's partial diff was not integrated. The controller implemented the correction on the clean feature branch and reviewed the complete candidate diff and fixture boundaries.

Base: `b03aea3cce4bd7cccf526c02b7ae1850d5f817b5` (`origin/main` is an ancestor). Candidate includes only Analyzer/shared traversal changes, regression tests, v1 safety contract, README/quick start, and package version metadata.

### Scan boundary changes and evidence

- Windows file candidates are filtered before `_entry_info`; excluded stable files do not reach `CreateFileW`. Directory probes use a trailing path separator with `FILE_FLAG_OPEN_REPARSE_POINT`/`FILE_FLAG_BACKUP_SEMANTICS`, then validate the opened handle. A native Windows fixture replaces a cached directory entry with a real `.pem` file before descent: `CreateFileW` returns `INVALID_HANDLE_VALUE`, the canary is never read, and only the eligible nested Markdown control is reported. The same test checks stable `.pem`, `.bin`, `.env`, a credential-like Markdown name, and a regular file at the `src` tree probe.
- A real junction installed after enumeration is opened as the reparse object and rejected before enumeration; the outside canary is not read or reported.
- Root and ancestor directory handles deny write/delete sharing while pinned. Native rename attempts during a content read were denied (WinError 5 on this Windows 11 host); an unpinned control directory rename succeeded.
- POSIX uses descriptor-relative enumeration/opening and checks pinned ancestry. A native WSL fixture replaced a directory after its entry snapshot; the replacement was rejected before opening its files. A second fixture replaced ancestry during an already-started read: that in-flight file's bytes were counted in memory, the detected change suppressed its finding, and an ordinary sibling remained in the report. POSIX does not provide an atomic check-and-read guarantee here; no snapshot or no-in-flight-read claim is made.

Windows environment: Windows 11 Home build 26300, NTFS, Python 3.12.10, pytest 9.2.0. POSIX environment: existing Ubuntu WSL, Python 3.14.4. WSL has no pytest installed; no dependencies were installed. The WSL fixtures ran directly against the same source with synthetic temporary roots.

### Commands and results

```text
python -m pytest -p no:cacheprovider -ra tests/test_analyzer.py
16 passed, 1 skipped (POSIX-only in-flight rename test)

python -m pytest -p no:cacheprovider -ra tests -k "analyzer or agentos or agent_os or code_search or auto_context"
130 passed, 475 deselected

python -m pytest -q -ra -p no:cacheprovider
573 passed, 33 skipped in 628.94s (0:10:28)

ruff check --no-cache src tests tools
All checks passed!

python tools/demo.py
complete; backend fixture (NO AI); tasks merged
```

The 33 full-suite skips are accounted for: one POSIX-only in-flight rename test on Windows; three headed Edge tests that require explicit `VANGUARD_TEST_HEADED_EDGE=1`, the pinned adapter, installed Edge and an interactive desktop; and 29 Obscura search tests whose fixture requires optional `websockets>=15.0.1`. No dependencies were installed. The WSL Ubuntu image has Python 3.14.4 but no pytest, so only the two native POSIX temporary-fixture race smokes ran there; this is not a Linux pytest run.

Additional acceptance evidence: research ledger validation is `valid: true` with 33 sources and 24 claims. The candidate CLI source entry point accepted `analyze --help` and displayed its options. That smoke used the feature worktree's `src` package directly because the shared `.venv/Scripts/vanguard.exe` resolves to the separate, dirty user checkout. No live model or real project scan was run.

No live client, opaque native reparse tag, network filesystem, same-device mount alias, or OS-level trace was tested. The Analyzer remains a heuristic inventory, not a security certification or model-quality measurement.

### Windows API provenance

`FILE_FLAG_OPEN_REPARSE_POINT` opens the reparse object rather than its target, and `FILE_FLAG_BACKUP_SEMANTICS` permits directory handles ([Microsoft CreateFile documentation](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilea)). The trailing-separator regular-file rejection was verified against native `CreateFileW` fixtures on this host; this behavior has not been established across all Windows filesystems. The implementation does not rely on the undocumented `NtCreateFile(FILE_DIRECTORY_FILE | FILE_OPEN_REPARSE_POINT)` combination; Microsoft documents a closed compatibility list for `FILE_DIRECTORY_FILE` ([NtCreateFile documentation](https://learn.microsoft.com/en-us/windows/win32/api/winternl/nf-winternl-ntcreatefile)).

### Candidate fingerprint and release identity

The SHA-256 fingerprint is computed over the normalized relative path, a NUL separator, the file length as an 8-byte big-endian integer, and raw file bytes, in sorted path order. It covers these nine candidate files: `README.md`, `START-HERE-RU.md`, `docs/specs/vanguard-ai-analyzer-v1.md`, `pyproject.toml`, `src/vanguard/__init__.py`, `src/vanguard/analyzer.py`, `src/vanguard/code_search.py`, `tests/test_analyzer.py`, and `tests/test_localworker_code_search.py`. This excludes this release handoff to avoid self-reference.

```text
SHA-256: fed7848cc740283a29948cf36db151d9cdf738358e63e25697825add8586f29d
```

Release identity: version `0.11.0`, annotated tag `v0.11.0`. The tag target and final commit OID are captured in the run's external release evidence record.\r\n