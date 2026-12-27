# Local run quality gate

Status: implemented vertical slice.

The gate is opt-in. A caller supplies a local manifest and a local evaluator
response to `vanguard quality-evaluate MANIFEST EVALUATOR_JSON`. The Python
seam is `vanguard.local_run_quality.evaluate_quality(manifest, response)`.

The manifest identifies one local artifact, its integer version, SHA-256,
rubric version, required criterion IDs, and a bounded revision budget. The
evaluator response must identify the same artifact and rubric and contain
exactly one result for every required criterion. A result uses only the
following values:

| Field | Allowed values |
| --- | --- |
| verdict | `pass`, `fail`, `abstain` |
| severity | `none`, `repairable`, `blocking`, `insufficient_evidence` |
| evidence | a whole `frame` or bounded pixel `region` |
| confidence | finite number from 0 to 1 |

The controller computes the decision. All criteria must be `pass` with
confidence at least `0.8` and valid evidence for `accepted`. A blocking failure
is `rejected`; a repairable failure is `revise` while budget remains and is
`rejected` when the budget is exhausted. Missing, malformed, foreign,
low-confidence, or abstaining evidence is `review_required`.

The public response contains only bounded IDs, versions, digests, criterion
verdicts, safe evidence locators, fixed reason codes, and `input_digest`. It
does not return the artifact path, evaluator observations, prompts, exception
text, or raw JSON. Every response includes `live_model_gate: not_verified`.

This slice computes a directed next revision but does not invoke a generator,
store a run checkpoint, or claim that a fixture evaluates a live model. Those
are separate seams for a later task. Existing `run`, `resume`, and disabled
workflows are unchanged.
