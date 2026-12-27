# Batch: async orchestration and provenance

## Screening

Queries run 2026-11-29: `site:docs.python.org 3 library asyncio task cancellation gather TaskGroup`;
`site:docs.python.org 3 library asyncio queues semaphore`; `site:w3.org PROV-O provenance data model`;
`site:c2pa.org specification content credentials provenance`; `research agent deep research benchmark
citation correctness`. Official Python, W3C and C2PA documents were retained as implementation/spec
evidence. Benchmark papers were retained for evaluation design, not as proof that any one agent is
generally reliable.

## Observations

- Python's `TaskGroup` provides structured task lifetime: tasks are awaited on context exit, and a
  non-cancellation failure cancels remaining tasks and is re-raised as an exception group [S-001].
- Cancellation is part of the contract. Cleanup belongs in `finally`, and swallowing
  `CancelledError` can break structured-concurrency components [S-001].
- `Semaphore` bounds concurrent work and `Queue(maxsize)` supplies backpressure; both are standard
  library primitives, so a first local implementation need not add an async dependency [S-002] [S-003].
- W3C PROV is a model for interoperable provenance across entities, activities and agents; a URL-only
  source record is weaker than a relation that says what produced, used or derived an artifact [S-004].
- C2PA uses signed manifests and a trust model. A validator reports states such as well-formed, valid
  and trusted; the consumer still interprets those signals and the asset itself [S-005].
- DeepResearch Bench separates report-quality judging from retrieval/citation measures, including
  citation accuracy and effective citations, which is a useful local evaluation shape [S-006] [S-007].

## Engineering interpretation

Use bounded structured concurrency only around independent discovery branches. Persist each branch's
query, source IDs, status and cancellation/error outcome before synthesis. Keep provenance as a graph
of source -> observation -> claim rather than treating a citation count as quality. Measure a serial
baseline against bounded parallel search and report citation support separately from coverage.

## Limits

The Python docs establish API semantics, not that parallel web search improves research truthfulness.
The benchmark studies specific systems/tasks; its metrics are suitable candidates for local fixtures,
not a universal quality guarantee. C2PA authenticity signals do not establish the truth of every
assertion in an asset.
