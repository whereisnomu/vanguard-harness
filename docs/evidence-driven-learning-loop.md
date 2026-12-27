# Operating the offline learning loop

Run the commands from the Vanguard checkout with its Python environment active. Use
`--repo` to select the project whose episodes or proposals you want to inspect. The
learning store lives under the Vanguard installation's `.vanguard/learning/<project-id>/`.

## Inspect and compare

```powershell
python -m vanguard.cli learn outcomes --repo .
python -m vanguard.cli learn compare --repo . --manifest examples/evidence-driven-learning-fixture.json
```

`outcomes` returns JSON groups by task category, evidence class, and opaque route and
strategy fingerprints. It counts controller attempts and reports verified coverage,
accepted/rejected/unknown outcomes, and observed duration, token and cost totals.

`compare` takes a frozen schema-v1 JSON manifest with a project ID, an explicit UTC
`as_of`, labeled baseline and candidate fingerprints, and scenario pairs of evidence
references. References include an ID, evidence class, and observation and expiry times.
Synthetic references use `fixture_only: true` and carry their own outcome and metrics.
The reserved `fixture-only` project ID requires fixture references throughout. For live
evidence use the project ID reported by `outcomes` and reference its controller episodes.

The comparison returns the manifest and evidence SHA-256 digests, per-scenario eligibility
and reasons, and aggregates grouped by category and evidence class. An eligible pair needs
two compatible observations in the same class. Missing, expired, conflicting or duplicate,
incompatible, unknown-outcome, and unverified live references are excluded from eligible
pairs, along with their unpaired counterparts. Inspect the reason and the eligible counts
before interpreting the totals. A metric with no observations has a null total. An observed
zero has a positive observation count. Two eligible pairs in a stratum meet the minimum
sample rule and can produce a `review` recommendation. Opaque fingerprints identify the
recorded execution route and strategy. Establishing the model version actually served
requires its own evidence.

## Fixture walkthrough

```powershell
$manifest = 'examples/evidence-driven-learning-fixture.json'
$first = python -m vanguard.cli learn compare --repo . --manifest $manifest | Out-String
$second = python -m vanguard.cli learn compare --repo . --manifest $manifest | Out-String
$first -ceq $second
$report = $first | ConvertFrom-Json
$report | Select-Object status, recommendation, proposal_eligible
$report.strata | Select-Object evidence_class, category, eligible_pairs
python -m vanguard.cli learn propose --repo . --manifest $manifest --scope workflow --acceptance 'Repeat the fixture checks' --rollback 'Retain the baseline workflow'
$LASTEXITCODE
```

Expect identical JSON, one `fixture` stratum with two eligible pairs and zero controller
coverage, `status: sufficient`, `recommendation: review`, and `proposal_eligible: false`.
The baseline has one accepted and one rejected result, with unknown cost. The candidate
has two accepted results and one observed zero cost. Proposal creation exits 1 with
`Comparison evidence is ineligible for a proposal`. This scenario exercises deterministic
aggregation and the proposal gate with synthetic data. Live evaluation requires a frozen
scenario set and rubric, repeated runs, observed route/version metadata, and a separately
authorized provider budget.

## Record a human proposal decision

For eligible live evidence, set `$manifest` to the reviewed live manifest. Use either
`route` or `workflow` scope and enter the actual acceptance and rollback criteria.

```powershell
python -m vanguard.cli learn propose --repo . --manifest $manifest --scope workflow --acceptance 'Meet the agreed acceptance criteria' --rollback 'Restore the approved baseline workflow'
```

Inspect the returned proposal and the comparison before deciding. Copy the returned
`proposal_sha256` and `evidence_sha256` into `$proposalHash` and `$evidenceHash`.
Set `$decision` to the person's explicit `approve` or `reject` decision.

```powershell
python -m vanguard.cli learn review-proposal --repo . --manifest $manifest --proposal-sha256 $proposalHash --evidence-sha256 $evidenceHash --decision $decision
```

Review checks the exact stored revision and recomputes the comparison against the same
manifest. Changed hashes, stale evidence, and conflicting decisions are rejected.
The decision is recorded in the project proposal store. Applying a change to
runtime behavior or trusted memory requires a separate authorized operation.
The existing repeated-signal lesson workflow uses these commands.

```powershell
python -m vanguard.cli learn status --repo .
python -m vanguard.cli learn review --repo . --proposal $lessonId --decision reject
```

`status` refreshes the project's run-quality report and supplies lesson proposal IDs.
The legacy `review` command records a decision on a lesson ID and can promote approved
lessons to project memory. Local `Memory.search` returns evidence-backed facts for the
selected project, ranks exact phrases first, and then matches all whole cue terms in
any order within the requested limit.

## Procedure and recovery

```powershell
python -m vanguard.cli validate examples/evidence-driven-learning-loop.json
python -m vanguard.cli validate examples/evidence-driven-learning-procedure.json
python -m vanguard.cli reconcile $runDir
python -m vanguard.cli resume $runDir
python -m vanguard.cli resume $runDir --retry-failed
```

The procedure uses plan v1. The spec and task prompts state applicability and
preconditions. Literal paths and selected skill refs bound the work, dependencies
order it, and declared checks and fixture observations define termination. Plan
validation checks structure and leaves execution to the existing authorization gates.
Require a human decision for secrets, destructive actions, external writes, permission
changes, deployment, and security-sensitive code.

Record the command, selected manifest and hashes, output or failure, and next step at
each checkpoint. Reconcile interrupted runs before resuming. Paused local work resumes in
the same worktree. Inspect failed checks and their evidence before requesting a new
attempt with `--retry-failed`. Stop for human review on scope, provenance, permission,
or reconciliation ambiguity. The controller reruns checks, verifies the literal diff,
and owns integration and final acceptance.

## Design sources

The brain-inspired synthesis motivates recording experience before forming reusable
knowledge. Controller episodes, derived reports, and reviewed lessons therefore have
separate write boundaries. [Brain-inspired agents synthesis](../research/brain-inspired-agents/synthesis.md)

The Keen synthesis describes repeatable experiments and the observed sensitivity of
transfer to equipment changes. Vanguard applies that lesson by freezing comparison inputs
and keeping fixture observations separate from live-route evidence.

The source-grounded study and evidence pack are included at
[`research/keen-carmack-sutton/`](../research/keen-carmack-sutton/), including the synthesis,
cited claims, source metadata, research notes, run state/events, and Sutton candidate index.
It is a bounded public-corpus map, not a claim that every Sutton paper or private Keen work
was reviewed. [Learning-loop specification](specs/evidence-driven-learning-loop.md)
