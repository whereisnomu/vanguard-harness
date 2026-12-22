# AgentOS for Windows v1 — handoff

Status: accepted after implementation and verification on 2026-12-12. The work is in the implementation worktree and is uncommitted.

## Delivered

- Simpler Windows onboarding through `Start Vanguard.cmd` and `Connect Vanguard to Client.cmd`, with Codex, OpenCode, and Pi options. `Connect Vanguard to Codex.cmd` remains as a compatibility entry point.
- `vanguard connect check <client>` checks the local executable, configuration, and (where configured) MCP handshake. Connection setup is explicit; it does not install OpenCode or Pi.
- `vanguard sessions list|show|handoff` reads Harness, Codex, OpenCode, or Pi local history. Listing is metadata-first. `--all-projects` exposes metadata only; reading requires a selected session and matching project.
- `handoff` produces a local, copyable preview. It does not resume a client session, write to the source history, or send content to a model. Historical text is labeled untrusted. MCP exposes read-only `vanguard_sessions_list`, `vanguard_sessions_show`, and `vanguard_sessions_handoff` tools.
- Russian quick-start and client connection guides document the paths and privacy boundaries.

## Research and architecture

The accepted ADR chooses a local user-space coordination layer for the first release. The AgentOS paper is treated as a research agenda, not as evidence of a ready-to-install product. The source and claim ledger validates successfully: 24 sources, 15 claims. See [the ADR](adr-agentos-windows-v1.md) and [the research synthesis](../research/agentos-windows-v1/synthesis.md).

## Verification

- Focused behavior suite: 52 passed.
- Full suite: 458 passed, 3 skipped in 632.77 seconds.
- Ruff: `ruff check src tests tools` passed.
- `tools/demo.py`: completed with the `fixture (NO AI)` backend.
- Research validation: valid, 24 sources and 15 claims.
- Live Codex smoke: installed `codex-cli 0.177.1`; App Server session listing returned `status=ok`, `scope=current-project`, `metadata_count=0` for this worktree. `connect check codex` reported the executable but found an existing configuration conflict, so it did not handshake. The existing Codex configuration was left untouched.
- OpenCode and Pi are not installed on this machine; those adapters were verified with fixtures only.

The full suite ran in the implementation worktree. Its `.tools` test path temporarily pointed to the existing local installation in the original checkout because this worktree has no `.tools` directory; the installation itself was not changed.

## Quick use

```powershell
vanguard connect check codex
vanguard sessions list --client codex --repo C:\path\to\project
vanguard sessions show --client codex --id <session-id> --repo C:\path\to\project
vanguard sessions handoff --client codex --id <session-id> --repo C:\path\to\project --task "Current task"
```

Replace `codex` with `harness`, `opencode`, or `pi` to inspect another supported history source. Review a handoff preview before copying it into a new session.

## Working copy

- Branch: `codex/agent-os-v1-impl`
- Worktree: `C:\Users\admin\.codex\worktrees\agent-os-v1-impl\vanguard-harness`
- No commit, push, or publication was performed.
