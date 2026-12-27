# Evidence driven learning loop

Status: implementation in progress on `codex/brain-inspired-learning-loop`.

## Purpose

Turn verified Harness runs into project-local evidence that can support later human
decisions. A run record is an episode; reports and comparisons are derived views; a
proposal is a reviewable suggestion. None of these artifacts changes a route, skill,
trusted rule, or model by itself.

The design applies the engineering lessons in
[`research/brain-inspired-agents/synthesis.md`](../../research/brain-inspired-agents/synthesis.md)
and [`research/keen-carmack-sutton/synthesis.md`](../../research/keen-carmack-sutton/synthesis.md):
keep evidence from experience, consolidate it separately, compare on repeatable scenarios,
track uncertainty, and use review as a control boundary. It does not claim that Vanguard
implements a biological model.

## User-visible outcomes

- An operator can inspect verified task outcomes grouped by project task category and
  exact opaque execution route/strategy fingerprints.
- An operator can compare baseline and candidate strategies offline on a frozen manifest.
- Fixture and live-route evidence are shown separately. Unknown and unverified results
  remain visible and are never silently counted as success or as zero cost.
- Evidence can create a project-local route/workflow proposal. A person reviews the exact
  proposal revision and its evidence. Review does not apply the proposed change.
- Reusable task procedures use the existing validated plan fields: preconditions and
  applicability in the task prompt/spec, allowed work in literal paths and skill refs,
  termination in acceptance checks, and recovery in pause/retry/escalation behavior.
- Memory recall first keeps exact phrase priority, then matches all meaningful query
  terms independently of their order when there is no exact phrase match.

## Episode contract

Episodes are immutable rows in the selected project's learning store. The controller writes
them at task-attempt finalization; workers cannot write them or mark their own result as
verified. The stable identity is derived from the project ID, run ID, task ID, and attempt.
Replaying the same identity and same contents is idempotent; the same identity with different
contents is a conflict.

Allowed facts are bounded metadata only:

| Field | Contract |
| --- | --- |
| Identity | Schema version, opaque project ID, safe run/task IDs, attempt, stable episode ID |
| Task | Allowlisted category or `unclassified`; no title, prompt, patch, or free-form notes |
| Strategy | Exact hashed profile/backend/model identifiers and bounded worker strategy label |
| Result | Controller verification state (`verified` or `unverified`), outcome (`accepted`, `rejected`, or `unknown`), check counts, and controller evidence reference |
| Evidence class | `live-route`, `fixture`, or `unknown`; route selection alone does not prove a specific served model version |
| Metrics | Retry/recovery/context-switch counts and duration/token/cost fields only when observed; absent values remain null |
| Provenance | Vanguard revision and safe project-relative reference IDs; no absolute paths |

Unknown, missing, stale, conflicted, or worker-claimed results are not eligible as verified
successes. Reject extra or secret-like fields. The store is append-only, durable, and scoped
to the existing project hash; it is not exported to a shared/global memory service.

## Comparison and review

An offline comparison reads a versioned frozen scenario manifest and project episodes. It
does not execute checks, load prompts, call providers, or run commands from a manifest.
Manifests have an explicit `as_of` time, project ID, scenario IDs, baseline/candidate labels,
and evidence references. Fixture entries are synthetic test data and cannot create a live
quality claim or an actionable route proposal. Live entries must resolve to controller-
verified project episodes. Duplicate identities with different values, incompatible
versions, expired evidence, and unknown outcomes are visible but excluded from the eligible
denominator.

Summary statistics report attempts, verified coverage, accepted/rejected/unknown counts,
and observed latency/usage. No confidence score is emitted until enough comparable trials
exist; sparse evidence yields `insufficient` and recommends `gather_evidence` or `review`.
This is a review suggestion, not an automatic mode switch. Results never change routing.

A route/workflow proposal contains its exact content hash, project ID, scope, baseline and
candidate fingerprints, minimum-sample rule, evidence IDs, limitations, acceptance criteria,
and rollback criteria. A decision is bound to the exact proposal hash and evidence set.
Rejecting or approving records a human decision only. It does not promote a lesson into the
legacy memory table or modify policy, configuration, skills, code, or model weights.

## Reusable procedure contract

Do not add an unchecked executable macro or a privileged action field. A reusable procedure
is a normal Vanguard task plan composed of existing tasks and skill references:

1. Applicability and preconditions describe when a task may start.
2. Its literal `paths`, existing skill references, and check commands bound the work.
3. Dependencies describe the ordered procedure; acceptance checks define termination.
4. Existing checkpoints, retry rules, and pause/escalation behavior define recovery.
5. Controller verification and integration evidence define successful completion.

An example plan must pass the regular validator. A procedure cannot widen filesystem,
network, model, or approval permissions.

## Compatibility and operations

Existing `learn status` and legacy `learn review` retain their meaning. New outcome,
comparison, and proposal commands are additive and project-local. Existing plan v1, memory,
MCP, and control-plane contracts remain unchanged. The documented CLI names and required
arguments are finalized with the implementation and exercised in the operator walkthrough.

Fixture output demonstrates schema behavior and deterministic aggregation only. It does not
measure LLM quality. A live evaluation requires a frozen input set, explicit scenario rubric,
repeats, observed route/version metadata, and a separately authorized provider budget.

## Acceptance

- Focused regression tests cover controller-only verification, idempotency/conflicts,
  partial writes, privacy rejection, project isolation, unknown versus zero, fixture/live
  separation, deterministic offline comparison, stale/conflicting evidence, review binding,
  procedure validation, and cue-aware recall.
- Existing CLI/JSON/MCP and memory tests pass.
- Both example plans validate, Ruff passes, the demo succeeds, and the full suite is run
  when the available runtime permits.
- A local handoff records commands, outcomes, the fixture-only limitation, skipped checks,
  user scenario, and diff review.
