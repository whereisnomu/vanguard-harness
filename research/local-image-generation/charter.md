# Research charter

## Primary question

Как построить в Vanguard устойчивый локальный image-generation pipeline для ComfyUI и других локальных backends: выбор Stable Diffusion/SDXL/Flux, inpaint/reference/ControlNet/IP-Adapter/LoRA, до пяти итераций с самопроверкой, агентская верификация, критерии приёмки и безопасное сохранение артефактов?

## Scope and exclusions

Bounded branches and deliverables:

1. `model-families`: compare Stable Diffusion 1.5, SDXL, Flux and other practical local families;
   deliver a compatibility/VRAM decision matrix.
2. `comfy-controls`: compare native img2img, inpaint, ControlNet, IP-Adapter, reference latent and
   LoRA; deliver a routing table for text-only, style, identity, pose and local-edit tasks.
3. `backends`: inspect ComfyUI and other mature local backends; deliver a minimal backend contract
   for submitting jobs, reading outputs, preserving workflows and collecting logs.
4. `quality-loop`: design a maximum-five-candidate loop with deterministic seeds, automatic checks,
   visual review, rejection reasons, stopping conditions and rollback.
5. `agent-protocol`: define independent research/critic roles, evidence handoff and how the
   coordinator selects a result without asking the user to judge every intermediate candidate.
6. `skill-packaging`: create a project-local skill and supporting references/scripts so later image
   requests invoke the protocol automatically.

Source boundary: prefer official ComfyUI, Stability AI, Black Forest Labs, Hugging Face model cards,
Diffusers, ControlNet and IP-Adapter primary documentation/repositories. Local observations come
from the running ComfyUI API, model inventory and generated artifacts. Current documentation is
preferred; older papers are included only for foundational behavior. Each branch has a concrete
artifact and acceptance check in the synthesis.

Exclusions: no public upload of user images, no secret collection, no automatic paid services, no
unreviewed third-party weight installation, no claim that a text prompt guarantees identity, and no
explicit sexual output. The five-pass rule is an upper bound, not a reason to waste compute after a
candidate meets acceptance criteria.

## Completion criteria

- Each substantive conclusion is linked to one or more source records and a specific locator.
- Contradictory or missing evidence and unresolved questions are made explicit.
- A reviewer can trace the synthesis back through claims to sources.
- Each recommendation records an adopt/defer decision, affected boundary, local acceptance check and
  rollback path.
- A project-local skill is installed and validated, with a documented five-candidate quality gate and
  a replayable local backend contract.
- At least one real local ComfyUI request is evaluated through the new loop or the missing capability
  is recorded with a concrete blocker.

## Research owner and start date

- Owner: user
- Started: 2026-11-29T22:16:56.548765+00:00
