# Research charter

## Primary question

Сравнить Honcho и текущую project-scoped SQLite-память Vanguard как основу памяти агента: semantic retrieval, traceability, reliability, privacy, cost, latency, offline behavior, idempotent sync and safe fallback; определить рекомендуемую Honcho-first архитектуру без передачи реальных пользовательских данных.

## Scope and exclusions

- Scope: Honcho's official SDK/API and self-hosting model; the Vanguard SQLite memory
  implementation; the contract between verified local facts and semantic recall; migration,
  outbox, retry, project isolation, privacy, cost, latency and offline behavior.
- Exclusions: no real user-data upload, no production Honcho account changes, no live cost or
  latency benchmark, no raw conversation/log replication, and no claim that semantic recall
  replaces evidence or run artifacts.

## Bounded subquestions

1. What does Honcho actually store and expose (workspaces, peers, sessions, messages,
   representations, search/context), and which operations are synchronous or asynchronous?
2. What does Vanguard SQLite currently guarantee (project scoping, evidence pointer,
   deterministic retrieval, write path, learning promotion and export)?
3. Which responsibilities should belong to Honcho, SQLite, and durable run artifacts in a
   Honcho-first design?
4. What failure and privacy controls are required for outbox delivery, retries, idempotency,
   project identity, redaction and degraded/offline reads?
5. What is the smallest CLI/configuration surface that makes migration and operations safe and
   repeatable without manual JSON copying?

## Source inclusion criteria

- Include official Honcho documentation, SDK source/API reference, self-hosting/configuration
  documentation, and the current Vanguard source/docs.
- Prefer primary sources for behavior and configuration. Use official product pages only for
  pricing or integration claims, and label time-sensitive claims with an access date.
- Exclude testimonials, benchmark marketing claims and third-party summaries unless they reveal
  a lead that can be verified in a primary source.
- Do not copy secrets, raw conversations or full copyrighted documents into this workspace.

## Completion criteria

- Each substantive conclusion is linked to one or more source records and a specific locator.
- Contradictory or missing evidence and unresolved questions are made explicit.
- A reviewer can trace the synthesis back through claims to sources.

## Research owner and start date

- Owner: user
- Started: 2026-11-29T14:30:10.449655+00:00
