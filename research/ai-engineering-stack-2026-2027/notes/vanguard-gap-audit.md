# Vanguard gap audit

## Observation from the current checkout

The repository already has a durable controller boundary: an explicit goal, validated spec and
task DAG, risk review, literal path ownership, Git worktrees, integration checks, checkpoints,
research workspaces, project-scoped memory and human review before shared-knowledge promotion.
The architecture document also explicitly says that a worktree is not an OS sandbox and that
the current implementation lacks a complete transactional link across Git, SQLite and JSON.

The existing `research/agent-harness-lifecycle-2026` synthesis is useful prior evidence, but this
study broadens the question from harness lifecycle to the complete AI-engineering operating model.
It already identifies the same next-layer gaps: secret/dependency/static scanning, browser/E2E
verification where relevant, standard usage capture, a release packet with provenance, backup/
restore drills, and candidate-only self-improvement.

## Mapping rule used in this study

Do not call a capability present because a document recommends it. Mark it **present** only when
the controller or repository enforces it and a repeatable check produces evidence. Mark it
**partial** when the artifact or policy exists but is not enforced end-to-end. Mark it **missing**
when it is only a documented intention or an external/manual step.

## Initial map

| Capability | Vanguard status | Evidence / gap |
|---|---|---|
| Goal/spec/DAG/checks | Present | Durable plan contracts and controller checks |
| Worktree/path isolation | Present for Git scope; not OS isolation | Architecture explicitly states this boundary |
| Research provenance | Present for source/claim workspace | No universal run → model → tool → artifact lineage yet |
| Evals | Partial | Benchmark fixtures exist in selected studies; no default per-project agent eval gate |
| Security scanners | Missing/optional | No bundled SAST, secret scan or dependency advisory gate |
| Tool/identity policy | Partial | Scoped worker tools and approvals exist; no general per-tool policy decision record |
| Durable recovery | Partial | Checkpoints/resume exist; no service scheduler or full external-effect reconciliation |
| Telemetry | Partial | Usage/events exist; no stable GenAI semantic schema or privacy-redacted OTel adapter |
| Cost accounting/routing | Missing as a run-wide control | Raw usage is not a unit-cost/accepted-outcome ledger |
| Backup/restore drill | Missing | Atomic file writes exist; full project/SQLite/research restore is not routinely tested |
| Shared KB promotion | Present as review gate | Promotion is separate and human-reviewed |

This note is a local implementation observation. External sources in the shared ledger support
the capability definitions and controls; they do not certify Vanguard.
