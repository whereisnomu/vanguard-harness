# Candidate quality gate

## Required request record

```json
{
  "request_id": "...",
  "acceptance": {
    "identity": "...",
    "composition": "...",
    "edit_region": "...",
    "style": "...",
    "safety": "..."
  },
  "backend": "comfyui",
  "model": "...",
  "workflow_or_prompt": "...",
  "candidates": []
}
```

Each candidate records `index`, `prompt_id`, `seed`, `workflow_hash`, `output_path`, structural
checks, visual checks, score, rejection reason and `selected`.

The run envelope is immutable after the first submission:

```text
run_id, backend, model_ref + hash, workflow/config + hash,
prompt, negative_prompt, width, height, steps, sampler,
scheduler, cfg, dtype, device, base_seed, protocol_version
```

## Checks

Structural checks are binary: job status is success, output exists, image dimensions are expected,
workflow/model/seed are recorded, and the file hash is available. Visual checks are binary for each
required criterion: identity/protected regions, composition, requested edit locality, style/quality
and safety. A candidate passes only when every required criterion passes; a score cannot override a
failed must-have.

For ComfyUI, submit through `POST /prompt` and resolve the returned `prompt_id` through
`/history/{prompt_id}` before retrying. A timeout is not evidence that no job was queued. Workflow
metadata embedded in PNG is useful but not sufficient; keep a sidecar manifest because metadata can
be disabled or lost during re-encoding. For Diffusers, keep the same manifest because the pipeline
does not provide the same ComfyUI metadata contract.

## Five-candidate policy

- Candidate 1: deterministic baseline.
- Candidate 2: one control change (mask/reference/ControlNet), if needed.
- Candidate 3: one sampling change (denoise/sampler/steps), if needed.
- Candidate 4: one prompt/model refinement, if needed.
- Candidate 5: reproduction of the best configuration or a narrowly justified alternative.

Stop early when all must-haves pass. After candidate 5, report the best artifact and the exact
failed criterion. Do not hide failure behind more prompt variations.

For a pure seed sweep, keep workflow/model/parameters immutable and derive
`seed[i] = (base_seed + i) mod 2^63`. For a repair sweep, start a new labeled sweep and change one
major variable at a time; do not mix repair candidates with an unlabelled seed comparison.
