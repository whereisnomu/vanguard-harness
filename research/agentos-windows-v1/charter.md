# Research charter

## Primary question

Как безопасно и доказательно реализовать первый AgentOS-подобный слой в Vanguard на Windows: простой multi-client onboarding и просмотр/продолжение локальных предыдущих сессий без потери контроля, приватности и проверки результатов?

## Scope and exclusions

- Scope: assess an AgentOS-like user-space control plane for the existing Windows-based Vanguard Harness. Compare the paper's conceptual architecture with operational systems and primary client documentation; verify which claims in the supplied `АГЕНТ ОС.md` are factual and current; map existing Vanguard CLI, MCP, durable runs and client setup; recommend a bounded first release for low-friction Codex/OpenCode/Pi onboarding and local cross-session discovery/handoff. The research supports an implementation in this checkout, not a claim that Vanguard replaces Windows.
- Subquestions:
  1. What does arXiv:2603.08938 actually propose, and does it provide empirical evidence or a runnable implementation?
  2. Which claims about Windows Agent Workspace/Agent ID/MCP registry/MXC/Agent 365 and open-source systems are supported by current primary sources?
  3. What established patterns from Symphony and official Codex/OpenCode/Pi client interfaces are applicable to quick setup, durable work, and session handoff?
  4. What session formats/storage can be safely and officially discovered on disk, and what privacy/path boundaries are needed?
  5. Which user-visible implementation slice is supported by evidence and fits Vanguard's existing contracts and tests?
- Exclusions: replacing the Windows kernel or GUI; unrestricted computer control; always-on triggers/daemon; external messaging, mail, hosted services or deployment; automatic policy/account/container changes; self-modifying instructions; unbounded session-history ingestion; treating conceptual papers, press material or social posts as product proof.

## Completion criteria

- Each substantive conclusion is linked to one or more source records and a specific locator.
- Contradictory or missing evidence and unresolved questions are made explicit.
- A reviewer can trace the synthesis back through claims to sources.
- Existing Vanguard behavior and gaps are mapped before the v1 recommendation; primary-source client support and privacy limits are stated per client.
- The recommendation separates conceptual research, documented product capability, and locally reproduced behavior.

## Research owner and start date

- Owner: user
- Started: 2026-12-12T15:25:06.024059+00:00
