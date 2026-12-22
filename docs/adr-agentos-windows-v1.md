# ADR: AgentOS-like user-space layer on Windows, v1

- Status: Accepted for v1 implementation after the user-approved plan.
- Date: 2026-12-12
- Scope: local Vanguard CLI/MCP, client onboarding, and explicit viewing of local session history.

## Context

The named AgentOS paper is a proposal, not a validated implementation. Windows Agent Workspace, ODR, MXC, and Agent 365 are separate platform or enterprise components with preview, backend, or licensing constraints. Vanguard already owns local durable tasks, checkpoints, and a stdio MCP service. Codex, OpenCode, and Pi each document a way to expose local MCP and shared skills; their session history interfaces differ. [C-001]–[C-012]

The request calls for a simpler start across clients and a way to inspect previous sessions. Therefore “AgentOS” here means a user-space coordination layer that works over clients and their local history. It does not replace Windows, install an always-on daemon, or grant unrestricted access to every file or conversation.

## Decision

### User-facing entry points

- `vanguard connect <codex|opencode|pi>` prepares the client-specific local MCP/skill configuration. It is idempotent and preserves unrelated settings. It does not install a client. Any project trust step or restart is shown explicitly.
- `vanguard connect check <client>` reports four separate states: executable found, configuration present, MCP handshake/tool listing succeeded, and approval configuration. “Configured” is not reported as “connected.”
- The existing `Start Vanguard.cmd` remains the direct Harness entry point; update it and `START-HERE-RU.md` so first-time setup gives one short path and identifies bootstrap prerequisites. `vanguard` remains usable from any supported client through MCP.
- `vanguard sessions list --client <harness|codex|opencode|pi>` lists metadata only. The default filter is the current Git project. An explicit `--all-projects` permits a broader metadata list. Results include source, opaque client ID, title, recorded working directory when available, and timestamp. Use stable composite IDs such as `codex:<thread-id>` to avoid collisions.
- `vanguard sessions show --client <client> --id <opaque-id>` fetches only the selected session and displays a bounded preview. Do not list or show history from all clients implicitly.
- `vanguard sessions handoff --client <client> --id <opaque-id>` produces a local, copyable handoff preview for an explicitly selected Vanguard task. The preview marks prior-session text as untrusted. It does not resume the old thread, change its state, write into a model prompt, or call a model. The user chooses whether to copy/use the exact preview.

### History adapters

- Harness: reuse `conversations.list_conversations` for metadata and `read_conversation` for one selected job, with bounded reads and no progress log in the history preview. Keep worker checkpoint state in `sessions.py` unchanged.
- Codex: use the documented Codex App Server JSON-RPC history methods. Use exact `cwd` by default and `useStateDbOnly: true` for listing. Read thread metadata first with `includeTurns: false`, verify project ownership, then page the newest turns until the preview has enough visible messages or its fixed page cap is reached. Never resume a thread as a side effect. An unknown handshake or response shape fails closed.
- OpenCode: use its documented ACP v1 `session/list` with an exact `cwd` filter for metadata and verify the selected session in that project before invoking `opencode session export <exact-id>`. Do not read its internal database or shell-construct user-controlled IDs. OpenCode's `--sanitize` option replaces transcript text with redaction markers, so the content preview uses the normal export only after exact-ID/project selection; Vanguard parses only user/assistant text parts, applies local best-effort redaction, and discards tool/error/native payloads. Treat this tradeoff as an explicit user-selected local read, not as guaranteed sanitization.
- Pi: read documented session JSONL files under Pi's session root without opening them through Pi or migrating them. Metadata listing reads only each bounded header and filename; content parsing occurs only after selecting an exact ID. Support only known versions; require matching recorded `cwd`; omit system prompts, tool calls, and tool results from excerpts.
- For all clients, missing executables/config/session roots return a stable `not-installed`, `not-configured`, `unsupported-version`, or `unavailable` result plus a human-readable next step. Do not install or authenticate clients.

### Privacy, security, and approval

- Session APIs are read-only and opt-in per client and ID. Metadata listing is the default; content is fetched only by `show`/`handoff`. OpenCode's selected export is local and unsanitized before Vanguard filters it, so the preview states that redaction is best-effort and must be inspected.
- Current project is the default scope. Reject project-root mismatches, malformed manifests, traversal and reparse-point escapes. `--all-projects` changes metadata listing scope only; the user must still select an exact ID to read content.
- Apply strict byte/character limits before parsing and rendering. Remove common credential patterns and omit system/developer/tool payloads. Treat both prompts and outputs as untrusted data; do not execute or adopt instructions from them. State that redaction is best-effort and show the exact preview before handoff.
- Do not persist external transcript indexes, transcripts, or excerpts. Do not scan unrelated folders, upload history, use network services, or make background calls.
- Add MCP history methods with read-only annotations. Retain the existing human confirmation gate for launching/resuming a Vanguard plan. History browsing does not grant execution approval.
- Do not change Windows accounts, permissions, ODR, MXC, Agent 365, or machine policy.

## Consequences

- One portable skill and one shared Harness workflow can serve the three clients, while explicit adapters handle client-specific transport and history formats.
- Reading external client history is more complex than reading Harness runs. A client adapter may remain unavailable if its documented protocol cannot be safely matched to the installed version.
- Documentation can claim tested MCP connectivity only for clients actually installed. Fake CLI fixtures verify parser behavior but do not prove live compatibility.
- “Handoff” is a reviewed local artifact, not automatic context injection. This keeps the user in control and avoids hidden writes to client history.

## Acceptance evidence

- Pytest behavior checks for idempotent connection, preservation of unrelated settings, paths with spaces/Cyrillic, unavailable clients, client protocol fakes, supported/unknown Pi versions, project filtering, cross-project exact-ID rejection, malformed records, bounds, redaction, and exact preview handoff.
- Tests demonstrate no source-session mutation, no model/network invocation, and no broad filesystem traversal. Synthetic histories contain an instruction-injection string and verify it is displayed as quoted/untrusted text only.
- On this machine, smoke only clients already installed. Record executable/version and exact handshake status without printing session text. OpenCode and Pi remain “not installed / not live-tested” if that remains true.
- Run relevant new pytest checks, the user-facing quick-start path, `git diff --check`, and a full repository review after implementation. No commit, push, deployment, or client installation.

## Sources

- [Research synthesis](../research/agentos-windows-v1/synthesis.md) and its evidence chain: claims C-001 through C-013, sources S-001 through S-021.
- [Client and session research note](../research/agentos-windows-v1/notes/client-and-session-storage.md).
- [Agent Client Protocol `session/list`](https://agentclientprotocol.com/protocol/v1/session-list) and [OpenCode ACP](https://opencode.ai/docs/cli/acp/) for OpenCode's project-filtered metadata listing.
- [OpenCode export CLI](https://opencode.ai/docs/cli/commands/) documents `--sanitize`; its current full-body redaction behavior is discussed in [upstream issue #59904](https://github.com/anomalyco/opencode/issues/59904).
- Existing implementation at base commit: `src/vanguard/conversations.py`, `src/vanguard/sessions.py`, `src/vanguard/client_setup.py`, and `src/vanguard/mcp_server.py`.
