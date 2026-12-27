# Research charter

## Primary question

Какие проверенные методы, источники и инструменты следует применять агенту для глубокого поиска информации и OSINT: постановка и расширение запросов, async/parallel search, discovery-to-verification, source provenance, contradiction handling, uncertainty, visual/vision evidence и безопасная остановка; как минимально и проверяемо улучшить Vanguard research skill и локальные библиотеки без автоматического доверия к непроверенным данным?

## Scope and exclusions

- Scope: evidence-backed methods for an agent that performs deep, source-grounded research over
  public material. The study covers (1) question decomposition, search planning and query expansion;
  (2) asynchronous/parallel collection with bounded fan-out, deduplication and checkpointing;
  (3) OSINT discovery-to-verification, source quality, provenance and chain of custody;
  (4) contradiction handling, uncertainty, citation completeness and abstention;
  (5) visual/vision evidence such as image provenance, OCR/metadata limits and cross-checking;
  (6) evaluation of research agents and measurable local fixtures; and (7) mapping the smallest
  reversible improvements to Vanguard's research skill, CLI/MCP surfaces and existing libraries.
- The research distinguishes source observations, engineering hypotheses and implementation decisions.
  It does not treat a tutorial, search snippet or model output as evidence without checking the
  underlying source and a precise locator.
- Exclusions: targeted identification or tracking of private people, doxxing, credential recovery,
  bypassing access controls, intrusive collection, malware or evasion, covert influence, scraping
  private data, automatic trust-memory promotion, model-weight training, and installing third-party
  packages/CLIs unless a later reviewed plan names the exact package, source and local destination.

## Completion criteria

- Each substantive conclusion is linked to one or more source records and a specific locator.
- Contradictory or missing evidence and unresolved questions are made explicit.
- A reviewer can trace the synthesis back through claims to sources.
- Every proposed change has an adopt/defer decision, enforcement point, expected benefit, failure
  mode, local acceptance check and rollback path.
- The final synthesis reports contradictory evidence, known blind spots, and whether a recommendation
  is supported by a primary source, a reproducible benchmark, or only an engineering hypothesis.

## Research owner and start date

- Owner: user
- Started: 2026-11-29T15:14:33.644481+00:00
