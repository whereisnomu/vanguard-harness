# Research charter

## Primary question

Что подтверждают исследования о деградации качества LLM при длинном и загрязнённом контексте, как отличить это от других ошибок и какие проверяемые механизмы должен применять Vanguard для защиты текущей задачи, истории Codex и handoff между моделями?

## Scope and exclusions

- Scope:
  - Define “context rot” operationally and compare it with context-window overflow, long-context
    retrieval/position failures, irrelevant or contradictory history, stale evidence, and losses
    caused by summarization/compaction.
  - Critically assess the user-provided Omid Saffari article against its cited primary research,
    including task design, model/version coverage, measurements, and limits on generalization.
  - Review peer-reviewed long-context and long-term-memory evaluations, plus current official
    OpenAI/Codex and Anthropic guidance for history, compaction, retrieval, and agent handoffs.
  - Audit the current Vanguard context lifecycle and identify controls that can be enforced by
    the controller without claiming control over Codex Desktop’s private conversation state.
  - Turn the findings into a bounded, observable Vanguard improvement with behavioral acceptance
    evidence and a durable handoff.
- Exclusions:
  - No universal “safe” token/message threshold or claim that shorter prompts always perform better.
  - No claim that a vendor’s engineering report is an independent benchmark.
  - No attempt to alter or inspect hidden Codex Desktop conversation state, model internals, or
    private reasoning; no chain-of-thought storage.
  - No automatic promotion of generated summaries or lessons into trusted instructions or shared
    memory.

## Completion criteria

- Each substantive conclusion is linked to one or more source records and a specific locator.
- Contradictory or missing evidence and unresolved questions are made explicit.
- A reviewer can trace the synthesis back through claims to sources.
- The article is checked against its underlying study and at least two peer-reviewed or primary
  evaluations; source limitations and publication status are recorded.
- The Vanguard audit cites concrete code/docs and distinguishes existing behavior from proposed
  behavior; any implemented improvement has a reproducible acceptance check.
- The synthesis states which parts Vanguard can enforce, which depend on Codex/model behavior, and
  what evidence would falsify the proposed control.

## Bounded subquestions

1. **Empirical behavior:** How do context length, evidence position, distractors, repetition and
   long-term conversational state affect task performance, and what do the studies not establish?
2. **Operational controls:** What do official OpenAI/Codex and Anthropic sources say about context
   compaction, conversation history, retrieval, tool output and clean agent handoffs?
3. **Vanguard application:** Which controller-owned invariants, current code paths and acceptance
   scenarios can reduce context-related errors while preserving evidence and avoiding false claims
   about the client’s chat history?

## Research owner and start date

- Owner: user
- Started: 2026-12-10T13:38:39.607324+00:00
