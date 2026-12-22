# Research charter

## Primary question

Как рефакторить локальный ComfyUI workflow для редактирования маленького прозрачного 3D/game-render персонажа так, чтобы сохранить лицо, позу и аксессуары, заменить только одежду/торс на мускулистый открытый торс и получить воспроизводимый неэксплицитный результат?

## Scope and exclusions

Scope is split into five bounded branches:

1. `local-repro`: record the exact local ComfyUI graph, input/output dimensions, alpha behavior,
   sampler settings and available node/model assets; deliver a reproducible baseline diagnosis.
2. `inpaint`: verify the official ComfyUI inpaint path and determine how to mask only the torso and
   coat while protecting face, gloves, belt and legs; deliver a minimal graph design.
3. `reference`: verify reference-image guidance options (ControlNet/IP-Adapter or equivalent) and
   check which compatible assets are actually installed locally; deliver an availability matrix.
4. `sampling`: compare resolution, denoise, sampler and CFG choices with one-variable probes on the
   attached image; deliver an acceptance table and rollback settings.
5. `acceptance`: define observable visual checks for identity, pose, accessories, torso edit,
   background/alpha and non-explicit output; deliver the final recommended workflow and open gaps.

Source boundary: technical claims use official ComfyUI documentation/repositories and primary model
or node documentation where available. Local observations are recorded as field notes with exact
API/UI evidence. Search is bounded to current documentation and the installed local runtime; older
guides are used only when they explain a still-relevant node behavior.

Exclusions: no external upload of the user's image, no public publishing, no secret collection, no
automatic installation of third-party packages or model weights, and no explicit sexual content.
The edit remains a fictional adult character with a non-explicit bare torso. Existing uncommitted
repository changes are out of scope and must not be reset, committed, or overwritten.

## Completion criteria

- Each substantive conclusion is linked to one or more source records and a specific locator.
- Contradictory or missing evidence and unresolved questions are made explicit.
- A reviewer can trace the synthesis back through claims to sources.
- Each recommendation records an adopt/defer decision, affected boundary, local acceptance check and
  rollback path.
- The local workflow produces at least one output that preserves the face/pose/accessories while
  changing only the masked torso/coat region, or the exact missing model/node capability is stated.

## Research owner and start date

- Owner: user
- Started: 2026-11-29T22:04:35.435315+00:00
