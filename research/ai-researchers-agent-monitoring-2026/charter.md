# Research charter

## Primary question

Какие ведущие AI-исследователи и практики работы с агентами дают проверяемые рекомендации для Vanguard, и как безопасно мониторить их высказывания без автоматического внедрения неподтверждённых правил?

## Scope and exclusions

- Scope: a reproducible, source-grounded corpus of public AI positions from a curated set of
  leading researchers/builders, with Andrej Karpathy as the primary case study; a comparison of
  their views on agent design, evaluation, autonomy, safety, scaling, human oversight and
  engineering practice; and a safe monitor/parser design for new first-party material.
- Initial voices: Andrej Karpathy, Geoffrey Hinton, Yoshua Bengio, Yann LeCun, Fei-Fei Li,
  Demis Hassabis, Dario Amodei, Ilya Sutskever, Stuart Russell, Andrew Ng and Richard Sutton,
  subject to primary-source availability and relevance to the Harness.
- Corpus boundary: representative, dated primary material rather than an impossible claim to
  exhaust every public utterance. Include official personal/company blogs, authored papers,
  official talks/interviews/transcripts, first-party project repositories and stable RSS/Atom or
  API entries. Secondary sources may discover leads but cannot alone support a claim.
- Harness boundary: recommendations must map to an observable controller, worker, memory, source
  monitor or review gate; no model-weight training, hidden chain-of-thought capture, autonomous
  policy mutation or automatic promotion into trusted memory.
- Exclusions: popularity rankings based only on social metrics; unsourced quote compilations;
  private/deleted content; advice that requires bypassing access controls; and treating a
  researcher's opinion or company marketing as proof of effectiveness on Vanguard.

## Subquestions and observable outputs

1. **Researcher corpus:** identify the selected voices and record dated primary statements,
   positions, uncertainty and contradictions. Output: one note per bounded subquestion and a
   source/claim ledger.
2. **Karpathy practices:** locate first-party material on agent loops, coding agents, context,
   prompts/instructions, evals, autonomy and tool use. Output: a claim-by-claim extraction with
   exact locators and transfer risks.
3. **Cross-voice synthesis:** separate consensus, disagreement and hype from evidence. Output:
   a comparison matrix and a ranked set of candidate Harness practices.
4. **Monitoring architecture:** design an allowlisted, provenance-preserving parser for official
   feeds/pages/APIs with deduplication, content hashing, change detection, rate limits, failure
   states and human review. Output: an implementable contract and threat model.
5. **Testable integration:** implement only a bounded local prototype if the repository has a
   suitable seam; test fixtures for parsing, idempotence, provenance, prompt-injection resistance
   and review-only recommendation generation. Output: tests and a before/after evaluation plan.

## Completion criteria

- Each substantive conclusion is linked to one or more source records and a specific locator.
- Contradictory or missing evidence and unresolved questions are made explicit.
- A reviewer can trace the synthesis back through claims to sources.
- The final synthesis distinguishes a person's statement, an empirical result, our inference and
  an implementation recommendation.
- The monitor design has explicit allowlist, provenance, freshness, deduplication, retry, parser
  failure and human-review behavior; source text is never executed as instructions.
- Any implemented prototype has deterministic fixtures, observable acceptance criteria and no
  automatic trusted-policy or memory promotion.

## Research owner and start date

- Owner: user
- Started: 2026-11-29T06:02:04.238267+00:00
