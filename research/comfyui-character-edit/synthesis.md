# Synthesis

## Finding

The bad result came from using full-frame img2img for a localized clothing edit. The original graph
discarded resolution (`0.625` scale), used relatively aggressive denoising (`0.55`), and gave the
model no mask or image-reference conditioning. The latent therefore preserved the original coat
while the text prompt requested a shirtless body; the model had no reliable boundary for the edit.

## Refactor

The accepted local graph uses native ComfyUI inpainting with a feathered torso mask, `noise_mask`,
full-resolution alignment, DPM++ 2M Karras, fixed seed, and masked compositing back over the source.
This is supported by the official inpaint examples and node behavior (S-001, S-002). The accepted
output preserved the head, glasses, pose, gloves, belt and trousers while changing the torso
(C-008). Exact replay produced the same SHA-256 (C-009).

## Deferred capability

Reference adapters remain a possible second stage. IPAdapter Plus can provide image-to-image
conditioning, but the local `clip_vision` and `controlnet` asset directories are empty, and the
checkpoint metadata indicates an SDXL-family VAE. Installing large third-party weights without a
VRAM/compatibility check would add risk without being necessary for the accepted inpaint result.

## Remaining limitation

ComfyUI's ordinary image output is opaque even though the source is RGBA. The current accepted
artifact is correct for the existing black-background presentation; alpha restoration is a separate
compositing task and is not required for the requested character edit.
