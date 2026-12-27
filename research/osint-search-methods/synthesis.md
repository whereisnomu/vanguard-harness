# Synthesis

## Interim evidence synthesis (2026-11-29)

The evidence supports a conservative research-agent loop:

1. Clarify the question into bounded subquestions and record the parent query for every expansion
   [C-008] [C-010].
2. Run independent discovery branches with structured concurrency, explicit limits, backpressure,
   cancellation and cleanup. Persist branch outcomes before synthesis [C-001] [C-002].
3. Keep a provenance graph from source to observation to claim, and distinguish a valid provenance
   signal from the truth of the claim itself [C-003] [C-004].
4. For visual material, record original/source, place, time, context, transformations and
   counterevidence; use reverse search/geolocation/chronolocation as corroborating checks, not as
   a single verdict [C-005] [C-006].
5. Evaluate the workflow with separate report-quality, citation-accuracy, supported-information
   and unresolved-gap measures. A larger source list is not a quality score [C-007].
6. Apply a separate privacy/safety gate before personal-data handling or operational action, and
   keep uncertainty and human review visible [C-009] [C-011].

## Vanguard fit and decisions

| Candidate | Decision | Enforcement point | Local acceptance | Rollback |
| --- | --- | --- | --- | --- |
| Add bounded async search dependency | Defer | No existing public async fetch boundary; current `source_monitor` is synchronous | Revisit only with a measured task-family baseline and exact package plan | Do not add dependency |
| Strengthen `vanguard-research` skill with query ledger, branch protocol, visual evidence card and metrics | Adopt | Researcher skill and workspace protocol | Skill review plus durable fixture/checkpoint tests | Revert skill commit |
| Preserve cumulative checkpoint history | Adopt | `src/vanguard/research.py::checkpoint` | Two successive checkpoints retain both `done` entries and validate | Revert one small code change |
| Add automatic truth scoring for images or sources | Defer | No reliable local oracle; provenance is not truth | Require a reviewed benchmark and human gate first | No runtime change |
| Add OSINT-specific external CLI/tooling | Defer | Would expand permissions and dependency surface | Exact package/source/install plan plus safety review | No install |

## Limits and open questions

The sources support workflow controls and evaluation shapes, not a claim that parallelism or query
expansion improves truthfulness in every domain. The current repository has no async web-fetch seam,
so the smallest justified improvement is skill/protocol guidance plus safer durable checkpoints. Open
questions: which matched Vanguard fixtures best measure recall versus citation support; whether a future
vision adapter can expose provenance without uploading assets; and whether an async source adapter is
needed after a measured serial baseline.

## Local validation batch (2026-11-30)

The reproducible fixture in `fixtures/async_vision_fixture.py` measured serial versus bounded
`TaskGroup`/`Semaphore` execution over eight synthetic branches. The bounded run produced the same
branch results, five unique source hashes after deduplication, observed cancellation after a failing
branch, and ran 3.3x–4.2x faster across two local runs. This establishes throughput and lifecycle
behavior only; it does not establish better factuality or citation support.

The visual/provenance fixture marked an asset `reviewable` with independent reverse-image and
geolocation checks, while rejecting a high-confidence `visual_model_guess` with no independent check.
The source -> observation -> claim chain was closed. This supports adopting the fixture as a teaching
and regression artifact, while deferring a production async collector and vision runtime until a real
public fetch/asset boundary, rate-limit policy, task-family baseline and privacy gate exist.
