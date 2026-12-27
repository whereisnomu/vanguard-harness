---
name: comfyui-quality
description: Use when the user says ComfyUI, Comfy UI, конфьюай, or asks to run, inspect, or evaluate a ComfyUI workflow or its generated images. Run a durable fail-closed generation-and-review loop with artifact evidence, targeted revisions, and explicit live-backend verification. Do not use for generic image tasks that do not involve ComfyUI.
---

# ComfyUI quality loop

Treat every ComfyUI request as a quality-controlled run, not a one-shot generation. The
completion criterion is an accepted artifact with evidence for every applicable criterion, or a
clear `review_required`/`rejected` outcome with the next action recorded.

## Start

1. Resolve the active project root and locate the workflow, model/checkpoint, and output folder.
   Preserve the user's original workflow; work from a copy or a versioned revision.
2. Detect the live backend before claiming a live run. Prefer the open ComfyUI UI when the user
   has provided it; otherwise use its local HTTP API. Record the backend URL, ComfyUI version,
   workflow hash, model/checkpoint, VAE, sampler, scheduler, seed, dimensions, denoise, LoRA or
   ControlNet inputs, and the operation/request ID. Redact headers, query tokens, credentials,
   and private remote URLs from persisted evidence; local `127.0.0.1`/`localhost` is preferred.
3. If the backend is unavailable, or only a fixture/HTTP stub is available, continue only with
   an offline contract test and label the result `live_model_gate: not_verified`.
4. Choose the rubric before generation. Read [the rubric and defect playbook](references/visual-quality-rubric.md)
   and create an applicability decision for every core criterion. A `not_applicable` decision
   always has a concrete reason; never omit a criterion silently. For portraits, always consider
   identity anchors, face, eyes, visible hands/limbs, clothing or gloves, composition, and prompt
   adherence.

## Run the loop

For every revision, use a Vanguard run/task when an external generation or more than one attempt is
needed. Keep an append-only record under `.vanguard/runs/<run-id>/` containing the artifact path,
SHA-256, revision index, workflow/model parameters, operation ID, evaluator response, quality
decision, and `next_action`. The controller owns the ledger: reserve the revision slot before the
external call, increment it monotonically, and never accept a new manifest that resets `spent`.
Use the following loop:

1. Generate one artifact and wait until the backend reports completion. Never treat a queued or
   partially written file as the candidate.
2. Re-open the exact output bytes and compute their digest. Confirm the file decodes as the
   expected image format, record its actual width/height/alpha state, and check every evidence
   region against those real bounds. Inspect the whole frame first, then the regions needed for
   local criteria. The evaluator must be a separate human, process, or model context with an
   `evaluator_id`, version, and context/run ID distinct from the generator. If independence,
   calibration, or actual access to the bytes cannot be evidenced, return `review_required`.
3. Produce one structured result for every applicable criterion. Each result needs a verdict,
   severity, confidence, and a frame or bounded pixel-region evidence locator. A crop is evidence
   for a local defect, not permission to skip the full-frame regression check.
4. Pass the manifest and evaluator JSON through the controller gate:

   ```powershell
   .venv/Scripts/python.exe -m vanguard.cli quality-evaluate manifest.json evaluator.json
   ```

   Accept only `accepted`. `revise` means apply only the returned targeted criteria; `rejected`
   stops the run; `review_required` stops automatic acceptance. Do not turn a low-confidence,
   missing, foreign, or contradictory observation into a pass.
5. For `revise`, spend a pre-declared bounded revision slot and make the smallest change likely
   to repair the named defect. After each new artifact, rerun the complete rubric, not just the
   edited crop. Use a new artifact version and digest every time. Never silently increase the
   budget or loop forever.
6. Checkpoint before any external generation call and after its result. If a resume sees an
   unknown operation outcome, reconcile by operation ID with the backend; until reconciled,
   remain blocked and do not resend the request. Give every stopped state a concrete `next_action`
   such as `human_review`, `reconcile_operation`, or `retry_with_targeted_revision`.

## Acceptance and reporting

- `accepted` requires every applicable criterion to be `pass`, confidence at least `0.8`, valid
  evidence, matching artifact identity/digest, matching rubric version, a complete applicability
  map, and an evidenced evaluator distinct from the generator.
- A blocking visual defect (for example malformed eyes, duplicate limbs, lost identity anchor,
  or an unrepairable format error) is `rejected` even when the evaluator's overall field says
  `pass`.
- An applicable criterion that cannot be seen because of crop, occlusion, or resolution is
  `abstain`/`review_required`, not a guessed pass.
- A repairable defect produces a structured `next_revision`; after the budget is exhausted it is
  `rejected` rather than regenerated indefinitely.
- Report the accepted artifact, reproducibility parameters, per-criterion decision, revision
  count, and remaining uncertainty. Keep evaluator observations and private paths out of the
  persisted public result. Preserve `live_model_gate: not_verified` unless the project has a
  separately calibrated live-model gate; backend reachability alone never changes it.

The current `quality-evaluate` slice validates the bounded JSON contract, digest, evidence shape,
confidence, and decision transitions. It does not itself prove evaluator independence, decode
image dimensions, or maintain a cross-process attempt ledger. The skill must perform those checks
around the CLI and stop at `review_required` when their evidence is missing.

Use the existing `vanguard-fast-browser` skill when visible UI interaction is required. Use the
project's `docs/specs/local-run-quality.md` as the controller contract; this skill adds the
ComfyUI-specific routing and visual review discipline.
