# Inpaint and reference research

## Source-backed findings

- ComfyUI's official inpaint examples use an image mask; the LoadImage node can open a MaskEditor.
- The built-in VAE Encode for Inpainting accepts a mask and `grow_mask_by`; the local runtime exposes
  both `VAEEncodeForInpaint` and `InpaintModelConditioning`.
- The official ComfyUI examples place ControlNet model files under `models/controlnet`.
- IPAdapter Plus is a primary custom-node implementation for image-to-image reference conditioning.
  Its SDXL path requires matching IPAdapter and CLIP Vision assets; FaceID variants add more runtime
  dependencies and are not the first choice for this small full-body source.
- The local `clip_vision`, `controlnet` and `style_models` folders are empty. Do not install large
  weights blindly; first run a native inpaint graph, then add a compatible reference adapter only if
  identity drift remains and VRAM allows it.

## Refactor decision

Adopt: native torso-only inpaint, full-resolution input, fixed seed, DPM++ 2M Karras, feathered mask,
and masked compositing over the original image.

Defer: IPAdapter/ControlNet installation until the native inpaint baseline is measured. Rollback is
the existing `Nova3DCGILV9_StyleTransfer` graph and the two repaired API payloads already in history.
