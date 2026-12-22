# AgentOS Windows v1.1 acceptance

## Scope

This release makes the existing Vanguard AgentOS session layer usable across Codex, OpenCode
Desktop and Pi. It adds a bounded cross-client search and an interactive, typed-confirmation handoff
into `prepare_task`.

## Contracts

- OpenCode lookup order is `PATH`, absolute executable path in `VANGUARD_OPENCODE_EXE`, then
  `%LOCALAPPDATA%/Programs/ai.opencode.desktop/resources/opencode-cli.exe`. Windows lookup probes
  explicit PATH entries, so an `opencode.exe` in the project working directory is not selected by
  accident. Connection checks are read-only.
- `sessions search` accepts `all`, `harness`, `codex`, `opencode` or `pi`. Metadata search is the
  default; `--all-projects` broadens metadata only. Content mode requires an explicit `--repo`,
  validates the Git root, rejects broad scope, and opens content only for metadata rows whose project
  exactly matches the selected root.
- Search reads at most 40 session rows per source and 160 rows overall. Results include per-source
  status and `incomplete_reasons`; a failed adapter or reached budget produces `partial` results.
  Search is ephemeral and writes no index.
- Snippets pass through terminal-control neutralization, secret-pattern redaction and size limits.
  Results preserve client, exact session ID and project provenance. Historical text is marked
  untrusted.
- `sessions import` requires an interactive stdin and stdout, an exact session ID, and explicit
  project path. It prints the complete effective JSON payload and requires a typed challenge bound
  to its SHA-256 prefix and a one-time random nonce. A match invokes `prepare_task` once with those
  exact preview bytes. Mismatch, cancellation, EOF or non-interactive use writes no plan. The source
  is never changed or resumed, and the prepared task remains planned.
- MCP offers bounded session search and handoff preview only. It has no history-import tool.

## Verification

Fixture tests cover resolver precedence and path handling, metadata-only behavior, all four history
sources, current-project content scope, redaction, scan limits, partial results, CLI/MCP parity and
the import confirmation flow. The runnable demo is labelled `FIXTURE` and uses no real client
history. The opt-in Windows smoke may exercise only OpenCode Desktop version, connect discovery,
ACP `initialize`, and `session/list` for current-project and all-project metadata scopes; it does not
export or read session content and does not change user configuration.
