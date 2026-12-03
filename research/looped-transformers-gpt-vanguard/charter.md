# Research charter

## Primary question

Какие архитектуры называют looped/loop transformers или recurrent-depth Transformer, что они реально меняют по сравнению с обычным GPT, какие есть первичные доказательства улучшения качества/обобщения, и есть ли обоснованный способ интегрировать это в Vanguard с ожиданием более качественных ответов?

## Scope and exclusions

- Scope: define the looped/shared-weight Transformer family; distinguish it from recurrent state-space or decoder architectures; explain training and inference mechanics, compute/latency trade-offs, adaptive-depth variants, and what the published experiments actually show; inspect both model-backend integration and software-level iterative refinement as ways to spend more inference-time compute in Vanguard.
- Exclusions: do not infer ChatGPT/GPT internals from a paper title or a social-media description; do not treat verbal self-critique/re-prompting as architectural weight sharing; do not implement or download a model; do not equate algorithmic length generalization with general assistant quality; do not treat a benchmark result as a production guarantee.
- Subquestions: (1) What architecture is meant, and how does shared-block recurrence differ from a standard Transformer and from adjacent recurrent architectures? (2) What primary studies exist through 2026-12-03, with what tasks, baselines, metrics, and limitations? (3) What model-backend and inference-time refinement paths does Vanguard expose today? (4) When does repeated same-model critique help or hurt, and what experiment would justify a follow-up pilot?

## Completion criteria

- Each substantive conclusion is linked to one or more source records and a specific locator.
- Contradictory or missing evidence and unresolved questions are made explicit.
- A reviewer can trace the synthesis back through claims to sources.
- The recommendation separates runtime integration feasibility from evidence of improved answer quality and names a measurable pilot before any implementation.

## Research owner and start date

- Owner: user
- Started: 2026-12-03T16:46:42.761486+00:00
