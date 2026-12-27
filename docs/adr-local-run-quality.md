# ADR: controller-owned local quality decision

Status: accepted for the local vertical slice.

The evaluator is an untrusted adapter. The controller owns artifact digest
verification, rubric completeness, evidence shape, confidence threshold,
budget accounting, and the final decision. This prevents a generator or an
evaluator's free-form explanation from accepting a frame with broken eyes,
duplicate limbs, lost identity anchors, or an invalid format.

The external seam is deliberately small: one pure Python function plus one
opt-in CLI command. It reads the artifact only from
the explicit local manifest and never uses an evaluator-provided locator as a
path or network request. Invalid and uncertain input fails closed to
`review_required`.

Revision is represented as a bounded, structured `next_revision` containing
criterion IDs and safe evidence locators. The gate does not start arbitrary
generation, so it cannot create an unbounded retry loop or repeat an external
side effect. The stable `input_digest` makes identical replays comparable.

Fixture tests prove the contract, redaction and decision transitions only.
Live ComfyUI/model quality remains an explicit human-reviewed gate and is
reported as `live_model_gate: not_verified` until a named backend, version and
human-reviewed artifact set are run.
