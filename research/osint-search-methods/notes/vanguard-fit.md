# Vanguard fit audit

## Baseline inspected

The current harness already has a project-local research workspace, source/claim validation,
review-only KB proposals, a synchronous allowlisted `source_monitor`, a researcher-role skill route,
and durable `state.json`/`events.jsonl` checkpoints. There is no public async web-fetch abstraction,
so adding an HTTP client would expand scope without a measured baseline.

## Adopted changes

- `.agents/skills/vanguard-research/SKILL.md` now defines a bounded search loop: frame, query branches,
  structured concurrency/backpressure, verification, provenance, vision evidence, evaluation and
  checkpointing.
- `src/vanguard/research.py` now appends checkpoint completion to the existing `done` history. A
  second checkpoint no longer erases the first handoff.
- `tests/test_research_cli.py` covers cumulative checkpoint history and the improved scaffold
  protocol.

## Verification

The focused research suite and linter passed after the RED/GREEN change. Full project checks remain
the final gate. No external package or CLI was installed, and no source-provided command was executed.

## Deferred

An async collector, automatic visual truth scorer, and OSINT-specific CLI remain deferred until a
matched serial baseline, exact dependency plan, privacy review and human acceptance gate exist.
