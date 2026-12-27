# Synthesis

## Result

The repeatable protocol is now packaged as the project-local `local-image-generation` skill. It
routes by invariant, records a replayable workflow, generates no more than five candidates, gates
each candidate structurally, performs visual review, uses independent agents for bounded sidecars,
and stops early only after all required criteria pass.

## Technical routing

Official Diffusers documentation supports mask-based inpainting for localized edits (C-001), SDXL
image-to-image/inpainting pipelines and size conditioning (C-002), ControlNet structural guidance
(C-003), and IP-Adapter reference conditioning (C-004). Black Forest Labs' official FLUX.1 repo
separates Fill, Canny, Depth, Redux and Kontext use cases (C-005). Therefore the protocol chooses a
control graph by the invariant being protected instead of treating every request as full-frame
img2img.

## Local verification

The ComfyUI structural checker passed against the accepted local job: success status, output file,
`240x496` dimensions, expected prefix and SHA-256. The checker deliberately does not claim visual
quality; that remains an image-viewer/critic gate (C-006).

The protocol was exercised on the real character-edit task. It stopped at candidate 3: two broad
img2img candidates failed localization, while the torso-only inpaint candidate passed the structural
gate and an independent visual critic (C-017, C-018).

## Model-family decision

Default to the currently working SDXL-family ComfyUI checkpoint plus native inpaint for localized
edits. Use SD1.5 when low VRAM and adapter breadth dominate. Route to FLUX.1 task variants when the
local machine can afford quantization/offload and the task specifically needs Fill, structural
Canny/Depth, Redux or Kontext editing. Defer FLUX.2/Qwen Image/SD3.5/HunyuanImage as heavier or
license-sensitive alternatives until a separate compatibility run justifies them.

## Deferred items

The skill is installed and validated, but broad backend support beyond the running ComfyUI instance
is a routing contract, not a live installation. Installing FLUX or IP-Adapter weights remains a
separate compatibility/VRAM decision. The active local example already has a successful native
inpaint workflow, so additional weights are not required to validate the protocol.
