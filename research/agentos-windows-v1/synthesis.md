# Synthesis: AgentOS-like layer for Vanguard on Windows

## Findings

The named paper proposes a Personal Agent OS and a natural-language data ecosystem. Its sections frame architecture, context mining, future evaluation and risks; it does not report an implemented system or measured results validating the proposal. Treat it as a design agenda, not as evidence that an AgentOS can already deliver the claimed effects. [C-001] [S-001]

The attachment combines real but differently scoped Microsoft components. Windows experimental agentic features are preview/experimental and require administrator enablement; ODR is a Windows MCP connector registry with prerelease caveats; MXC enforcement depends on a chosen backend; Agent 365 is a licensed enterprise management service, distinct from Entra Agent ID. None supplies a universal cross-client personal-session history layer. [C-002] [C-003] [C-004] [C-005] [S-002] [S-003] [S-004] [S-005] [S-006]

Symphony offers transferable engineering patterns: one durable task state, explicit workspace ownership, recoverable orchestration, and visible operational logs. Its repository describes a trusted-environment engineering preview and its spec is Draft v1 for an issue-tracker workflow. The reported outcomes are team-specific and do not establish a general-purpose operating system. [C-006] [S-007] [S-008] [S-009]

All three target clients document shared `.agents/skills` discovery and local MCP integration. A single Vanguard skill can therefore describe the common workflow, while client adapters preserve separate MCP configuration, trust, and approval semantics. [C-007] [S-011] [S-012] [S-014] [S-015] [S-016]

Official history interfaces can support an explicit read-only view: Codex App Server has project-filtered, paginated thread history methods; OpenCode ACP lists session metadata with a `cwd` filter and its CLI exports one selected session; Pi documents versioned JSONL sessions that can be parsed without invoking its session loader. Each still needs client-specific boundaries and a privacy review. [C-008] [C-009] [C-010] [C-014] [S-010] [S-013] [S-017] [S-022] [S-023]

Vanguard already has durable job artifacts and repository-scoped list/read helpers. The gap is a user-facing list/show surface and adapters for other clients; `sessions.py` already stores worker checkpoint state and must remain distinct from conversation history. [C-011] [S-018] [S-019] [S-020]

## Recommendation

Implement Vanguard as a local, user-space coordination layer rather than a replacement Windows operating system: one simple command to connect/check Codex, OpenCode, or Pi; one shared portable skill; and explicit session discovery and viewing for Harness and documented clients. Do not make Windows ODR, MXC, Agent 365, a background service, or broad filesystem search a dependency. [C-012]

Make session listings metadata-only by default and scoped to the current project. Require a client selector and explicit session ID before showing content; support a separate explicit all-projects listing. Show the source client/project/time and read-only status. Limit excerpts, redact common secrets, omit system prompts and tool payloads, and wrap displayed text as untrusted history. A handoff command should render an exact preview and produce a local copyable block; it must not resume a thread, alter source history, or send content to a model silently. [C-013]

For Codex, use its documented App Server protocol, constrain `thread/list` by exact `cwd` unless all-projects was explicitly selected, set `useStateDbOnly: true`, read thread metadata without turns, then page bounded turn history without resuming. For OpenCode, use ACP `session/list` with an exact `cwd` filter, then export only an exact selected ID for a bounded local preview; the `--sanitize` option replaces transcript text and an upstream issue reports remaining native/error/path data, so it is not treated as a complete safety filter. For Pi, parse only documented known JSONL versions under the configured Pi session root, use header/filename metadata for discovery, filter by the stored working directory, and never invoke migration/loading behavior. If a client executable or session root is unavailable, report `not-installed` or `unavailable`, with a next step, without installing anything. [C-008] [C-009] [C-010] [C-014] [C-015]

Preserve the existing confirmation gate for launching/resuming tasks, and add list/show MCP tools as read-only. Expose history via a small CLI/launcher menu as well, so Harness can be used without relying on a particular model client. Keep browsing and handoff separate from execution approvals. This is the lowest-change path through Vanguard's existing contracts. [C-011] [C-012]

## Support and evidence status (2026-12-12)

| Area | Documented support | Local reproduction |
| --- | --- | --- |
| Shared skills | Codex, OpenCode, Pi document `.agents/skills` discovery | Existing Vanguard skill is present; new adapters still need checks |
| Local MCP | All three document a local MCP path; Pi project config requires trust | Vanguard stdio server exists; only currently installed clients can be smoke-checked |
| Prior sessions | Codex App Server pagination, OpenCode ACP `session/list` and CLI export, Pi JSONL have documented interfaces/formats | Implemented with fixture tests; live smoke status is recorded in the handoff |
| Windows AgentOS components | Microsoft documents separate preview, platform, SDK, and enterprise components | Not required for Vanguard v1; no OS account or policy changes planned |

Documentation establishes a supported interface, not installation or authentication on a particular machine. The implementation must report those runtime states separately and must not present fixture tests as a live-client test.

## Unresolved implementation details

- Live checks prove compatibility only for the clients already installed. An installed client's missing auth/config or protocol mismatch remains unavailable rather than an automatic install or fallback.
- Fixture tests cover OpenCode's ACP v1 list and CLI export; live integration status is separately reported in `docs/agentos-windows-v1-handoff.md`.
- Redaction reduces risk but cannot prove an excerpt contains no sensitive information; the user must inspect the exact preview.
- Do not infer native approval parity across clients. Vanguard's own explicit launch/resume gate remains authoritative.
