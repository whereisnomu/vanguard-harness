# ComfyUI visual quality rubric

Use this reference after the skill has been triggered and before the first generation. Keep the
rubric versioned with the run. Criterion IDs are stable lowercase IDs; use only criteria that are
applicable to the brief, but record why an omitted criterion is not applicable.

## Core criteria

| Criterion ID | Inspect | Typical failure | Default severity |
| --- | --- | --- | --- |
| `prompt_adherence` | objects, actions, style, and constraints named in the brief | missing or contradictory subject/detail | `repairable` |
| `composition` | framing, relative placement, crop, pose, and negative space | drift from required layout or crop | `repairable` |
| `identity_anchor_preservation` | reference-specific face, hair, clothing, or other anchors | identity drift after img2img/inpaint | `blocking` when identity is required |
| `face_eyes` | face geometry, eye count, gaze, pupils, eyelids, symmetry | malformed eyes, extra eyes, fused features | `blocking` |
| `anatomy_duplicate_limbs` | visible hands, fingers, arms, legs, joints, and silhouettes | extra/missing/fused limbs or fingers | `blocking` |
| `material_clothing_glove` | garment boundaries, texture, seams, and named gloves/props | broken glove/hand boundary or melted material | `repairable` or `blocking` if required |
| `artifact_integrity` | dimensions, file readability, alpha/background requirement, no partial output | corrupt, truncated, wrong format, partial write | `blocking` |

Add domain criteria for text, logos, products, or multi-character scenes. Do not let a strong
composition score compensate for a failed mandatory local criterion.

## Evidence rules

- `frame` evidence addresses the whole image.
- `region` evidence uses integer `x`, `y`, `width`, and `height` inside the image bounds.
- A locator proves where the observation was made; it does not prove that the observation is true.
  Calibrate evaluator accuracy against human labels before treating a live gate as verified.
- Record the visible fact, not a vague score: e.g. “right glove contour merges into wrist at the
  lower-right region,” or “both eyes have visible pupils and separate eyelids.”
- When the criterion is not visible, use `abstain` with severity `insufficient_evidence`.
- Store an applicability map for every core criterion. `not_applicable` requires a reason such as
  “hands fully occluded”; absent is not the same as not applicable.
- Store evaluator identity and context separately from generator identity. A model that receives
  the generator's self-reported verdict is not independent. If the evaluator cannot inspect the
  exact bytes, the result is `review_required`.

## Targeted revision playbook

Use the narrowest intervention that can fix the defect, then re-evaluate the entire image:

- `face_eyes`: use a face/detail or regional inpaint pass with conservative denoise; compare
  identity anchors and composition against the prior accepted candidate.
- `anatomy_duplicate_limbs`: mask only the affected limb/hand and preserve the rest of the frame;
  reject if the repair creates a new silhouette or identity regression.
- `material_clothing_glove`: use a mask that includes the boundary between hand and material;
  check both the local seam and the full arm/pose afterward.
- `composition`: repair conditioning or regenerate the composition; a face crop cannot validate
  a composition change.
- `prompt_adherence`: fix the prompt/conditioning and rerun every criterion; do not ask the
  evaluator to reinterpret the brief after seeing the candidate.
- `artifact_integrity`: regenerate or repair the export path; never pass a partial file because
  the image viewer displayed a cached frame.

## What counts as a live check

The following are evidence levels, not interchangeable claims:

1. **Fixture contract**: controller transitions, redaction, digests, and budgets. Useful for
   regression tests; it says nothing about model quality.
2. **HTTP/UI reachability**: ComfyUI accepted a request or its UI is open. It does not prove the
   output is correct.
3. **Live candidate**: a named backend/model/workflow produced bytes, and the evaluator inspected
   those exact bytes.
4. **Calibrated live gate**: live candidates were compared with blind human labels, including
   false accepts, false rejects, abstentions, and difficult cases such as small eyes or occluded
   hands. Only this level may justify changing a project policy from `not_verified`.

## Durable run record

For a run with revisions, keep an append-only ledger under the Vanguard run directory. Each record
must contain:

```json
{
  "run_id": "...",
  "revision_index": 0,
  "operation_id": "...",
  "artifact_sha256": "...",
  "workflow_sha256": "...",
  "generator": {"id": "...", "model": "...", "version": "..."},
  "evaluator": {"id": "...", "kind": "human|process|model", "context_id": "..."},
  "decision": "accepted|revise|rejected|review_required",
  "next_action": "..."
}
```

Reserve the next revision before dispatching to ComfyUI. An interrupted or unknown operation
keeps its slot and requires reconciliation by `operation_id`; a new manifest cannot reset the
ledger.
