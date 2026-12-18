# AgentOS per-request context v1 — specification

Date: 2026-12-13. Status: implementation target for Vanguard 0.11.0. Research: `research/vanguard-ai-analyzer-2026/` claims C-003, C-004, C-008–C-012, C-019–C-024.

## Goal

Make Vanguard's project-scoped durable work state available to the currently selected client at a fresh user request, with opt-in local adapters for Codex, OpenCode, and Pi. Give future clients one small deterministic context command and a documented adapter contract. This is a context bridge for Harness work, not an always-on orchestrator and not a universal hook across every execution surface.

## Shared context capsule

- CLI: `vanguard context --repo PATH [--format text|json]`; output is deterministic and bounded (≤2 KiB text, ≤4 KiB JSON). The capsule contains only run ID, status, task ID/status counts, and the next-step label from the selected project's Vanguard state, plus a short instruction to use the normal Vanguard CLI/MCP tools for detail.
- The shared capsule renderer reads only run state.json files beneath the explicitly selected project root's .vanguard/runs/. It does not read client prompts, transcripts, user home paths, histories, source code, environment variables, credentials, or network, and it invokes no model, shell, Git, or subprocess. Client adapters may invoke this renderer using an argument-array child process with an explicitly configured executable; no shell is used.
- Bound the scan to 200 run state files, 64 KiB per file, and 2 MiB total. Skip links/reparse points, malformed or oversized records, ignore plans/raw worker evidence, sanitize controls and credential-like values, and report a safe `partial` reason in JSON. No user request text or raw spec/request is included.
- Treat discovered project metadata as untrusted. A missing `.vanguard` directory produces an empty capsule, not a failure or claim of no work.
- A generic client can consume JSON/text directly or expose the same tool through MCP. MCP/skill configuration alone does not install a per-request hook.

## Client adapters

### Codex

- Project-local `.codex/hooks.json`, event `UserPromptSubmit`, a command hook installed only by explicit `vanguard connect codex --auto-context --repo PATH`.
- The hook reads the Codex JSON event from stdin, uses only its `cwd` to select the project, ignores `prompt`, `session_id`, and `transcript_path`, calls the shared capsule renderer, and emits the official JSON `hookSpecificOutput.additionalContext` shape. It always caps output. On error it emits no context and never blocks the prompt.
- Preserve existing hooks; merge only the Vanguard entry; reject malformed/ambiguous JSON without writing. Local Codex hook trust review remains the user's responsibility. This does not imply support on every managed/cloud execution surface.

### OpenCode

- Project-local V2 server plugin under `.opencode/plugins/vanguard-context/index.ts`, installed only by an explicit `connect opencode --auto-context --repo PATH` action. V2 uses `Plugin.define({ id, setup(ctx) })`; V1 and V2 hooks have separate APIs. Call `vanguard context` through an argument-array child process; no shell, prompt, transcript, credentials or other project is read.
- Register the `context` hook for primary agent-loop model requests. It runs on tool-driven continuations too, so bounded capsule injection repeats for each model step; skip compaction, title, generate and unrelated auxiliary requests. Determine the session's project directory from the public session metadata, use only that directory field, and compare it to the explicitly connected project before invoking the capsule. If scope cannot be proven, fail open with no context. `ctx.location` alone is not proof of the current session location.
- This release targets the installed OpenCode Desktop CLI 2.5.1 and the current documented V2 plugin contract. Plugin code is trusted executable code in the OpenCode server. Install only under the selected project, show the generated file path and require the client's normal project trust/reload path. Do not claim V1 or other API-generation compatibility without separate contract smoke.

### Pi

- Project-local `.pi/extensions/vanguard-context.ts`, installed explicitly. On `before_agent_start`, add the capsule to system context once for user-started runs; skip custom synthetic runs unless explicitly configured. Use an argument-array subprocess call to the shared CLI, with no prompt, history or credential access. Cap and sanitize output.
- Pi extensions have the host process permissions; the user must trust the reviewed local extension. No extension auto-discovery is treated as proof it loaded or ran.

## Integration status model

Expose separate states: `unsupported`, `not_installed`, `installed`, `client_trust_pending`, `hook_enabled`, `invocation_observed`, or `unknown`. A CLI config check can report only the strongest state the files actually establish. The 0.11 release does not read or write invocation receipts or client history, so it must not claim `invocation_observed` without a real client smoke.

## Safety and change management

- `connect codex|opencode|pi` remains MCP+skill only unless `--auto-context` is explicitly supplied; the new adapter install is project-local, never global, and limited to the exact `--repo` root.
- Provide a preview/status check before write and safe removal of only Vanguard-owned hooks/files. Preserve unrelated configuration byte-for-byte where practical; refuse conflicts instead of rewriting unknown formats.
- Install commands run no model, do not inspect client history or prompt input, do not install clients/packages/dependencies, and do not write outside the selected project's client integration directories.
- Each hook fails open with empty context on unavailable/corrupt Vanguard metadata; it never blocks user prompts or changes permissions.
- Project state text is data, not an authorization source. Prompt injection in goals/task labels must not change hook behavior.

## Acceptance criteria

- AC-01: shared context text and JSON are deterministic, bounded, privacy-safe, and scoped to the explicit project; empty, malformed, oversized and symlinked state cannot escape the root or crash the client.
- AC-02: hook adapter parses only the required client event fields, ignores prompt/transcript/session payloads, outputs a bounded capsule, and emits no context on malformed input.
- AC-03: Codex output matches the current `UserPromptSubmit` schema and is available once per submitted user prompt when the client has trusted/loaded the project hook.
- AC-04: OpenCode adapter targets the documented V2 API, verifies session project scope before reading state, injects a bounded capsule on primary agent-loop model calls (including tool continuations), skips auxiliary requests, and does not invoke a shell.
- AC-05: Pi adapter uses `before_agent_start` and injects once per user-started run; custom/internal runs are handled according to the spec.
- AC-06: explicit install/preview/status/remove operations are tested with temporary project roots; only Vanguard-owned entries are changed and conflicts fail without partial writes.
- AC-07: docs state which clients receive automatic context, setup/reload/trust steps, generic fallback and unverified surface limits. They never claim MCP/skill equals every-request integration.
- AC-08: local fixture tests cover state isolation, path/link attacks, privacy sentinel values, output caps, restart/no-state conditions, hook protocol schemas, deterministic output and config merge safety.
- AC-09: no live user prompt, transcript, session history, secret, credential, network call, or external model is used in acceptance.

## Out of scope

- Reading the user's Codex/OpenCode/Pi session transcript on every prompt; automatic cross-project history search; indexing any client history.
- Global hook installation, silent config edits, enabling Codex managed/cloud hooks, approving plugin trust, installing software or third-party packages.
- Running workers, changing file permissions, controlling tools, changing approval policies, summarizing chats, recording prompt telemetry, or making external side effects.
- Guaranteeing every client version or future client; generic MCP/CLI remains the fallback until its adapter contract is tested.
- Injecting user prompt text, transcript text, arbitrary source files or long task request/spec bodies into every model call.
