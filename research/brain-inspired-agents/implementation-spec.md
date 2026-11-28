# Implementation specification: deterministic cue-aware memory recall

Status: implemented as the first reversible slice on 2026-11-28.

## Goal

Improve recall when a task refers to a verified project fact with the same cues in a
different word order, without introducing embeddings, hidden model state, cross-project
retrieval, or automatic memory promotion.

## Contract

`Memory.search(project, query, limit)` keeps the existing behavior and adds one fallback:

1. exact case-insensitive substring matches are preferred;
2. if there is no exact match, a fact matches when every query token is present in its
   content, independent of order;
3. empty query returns the newest facts as before;
4. project scope, evidence requirements, result limit, and deterministic ordering remain;
5. punctuation-only queries do not become a wildcard or return unrelated facts.

This is lexical cue matching, not semantic similarity. It is intentionally small enough to
remove by reverting one code change.

## Acceptance evidence

- RED: `test_memory_retrieval_accepts_reordered_contextual_cues` failed against the old
  literal-substring implementation.
- GREEN: the focused retrieval, project-scope, and learning tests pass after the change.
- Required follow-up: full unit suite, Ruff, demo, and diff review.

## Deferred pilots

Selective replay, typed decision episodes, uncertainty modes, versioned lessons, and
active-set budgets remain proposals. They require a frozen benchmark, baseline, telemetry,
human review, and rollback before entering core behavior. This slice does not modify trusted
rules, model weights, remote permissions, or the learning approval gate.
