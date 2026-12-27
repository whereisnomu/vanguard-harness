---
name: local-image-generation
description: "Generate or edit images with a local ComfyUI, Stable Diffusion, SDXL, Flux, or similar backend. Use when the user asks for local models, ComfyUI, image generation/editing, or iterative candidate review; route ordinary cloud-only image requests elsewhere."
---

# Local Image Generation

Use a quality-gated local generation loop. The deliverable is a selected image plus a replayable
workflow, not merely a prompt or the first successful API response.

## Run

1. Turn the request into an acceptance contract: subject/identity, composition, changed region,
   style, safety boundary, output format and what would make a candidate unacceptable. If a source
   image exists, inspect it and record dimensions, alpha/background and the protected regions.
2. Inspect the local backend before choosing a graph: health endpoint, installed checkpoints, model
   family, available custom nodes, reference/control assets, VRAM and output directory. Treat a model
   name as untrusted until the runtime loads it successfully.
3. Choose the smallest control scheme that can satisfy the contract. Read
   [references/routing.md](references/routing.md) when choosing between text-to-image, img2img,
   inpaint, reference conditioning, ControlNet, IP-Adapter and LoRA.
4. Prefer a replayable backend API or saved workflow JSON. Pin the model, workflow, seed policy,
   sampler, scheduler, denoise, dimensions and output prefix. Save the request payload before the
   first candidate.
5. Generate at most five candidates. Candidate 1 is a baseline. Each later candidate changes one
   major variable (mask/control, denoise/sampler, prompt, model or seed) and records why. Do not
   spend the remaining budget after a candidate passes all required checks.
6. Gate every candidate with the structural checker in `scripts/comfyui_quality_gate.py` when the
   backend is ComfyUI, then visually inspect the actual image with an image viewer. Use an
   independent critic agent for complex identity/composition judgments when delegation is available.
   Record pass/fail and a concrete rejection reason; a successful job status is not visual proof.
7. Select the highest-scoring candidate that passes every required criterion. If none passes after
   five, return the best candidate, the failed criteria and the missing capability; do not enter an
   unbounded retry loop.

## Agent split

Delegate only bounded, non-overlapping work: model/backend compatibility research, control-graph
research, or independent visual critique. Give each agent the acceptance contract and a distinct
output. The coordinator owns the final selection, shared ledgers and workflow integration; agents
do not overwrite shared research files.

## Persistence and safety

Store the prompt, negative prompt, workflow/API payload, backend/model identifiers, seed, candidate
paths, structural report, visual review and final decision in the active Vanguard research/run
workspace. Keep secrets out of artifacts. Install local nodes or weights only after checking exact
source, base-model compatibility, disk/VRAM cost and rollback; record the install decision.

For the detailed candidate schema and stopping rule, read
[references/quality-gate.md](references/quality-gate.md). For current project evidence and local
ComfyUI examples, use `research/local-image-generation/` and the earlier
`research/comfyui-character-edit/` workspace.
