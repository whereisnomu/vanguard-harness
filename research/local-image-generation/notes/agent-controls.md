# Agent memo: ComfyUI controls

The controls agent confirmed the routing table:

- native img2img for broad restyle;
- native inpaint for localized edits;
- `VAEEncodeForInpaint` for masked latent sampling and `InpaintModelConditioning` only when the
  checkpoint's conditioning path supports it;
- ControlNet/T2I Adapter for pose/depth/edge structure, with preprocessor compatibility checked;
- IP-Adapter for visual identity/style reference, with matching adapter and CLIP Vision assets;
- ReferenceLatent only for edit models that explicitly support reference latents;
- LoRA for repeatable learned concepts, not local pixel protection.

The agent emphasized that ControlNet does not automatically preprocess hints, IP-Adapter variants
must match the base family, and inpaint mask width/growth controls boundary quality. This memo is
source-backed by official ComfyUI examples/core and primary node repositories; the detailed URLs are
recorded in the study's sources ledger.
