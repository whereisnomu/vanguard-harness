# Local image-generation routing

Choose by the requested invariant, not by prompt length.

| Request | First route | Add control when | Main failure signal |
|---|---|---|---|
| New image, no source identity | text-to-image | composition or pose matters | prompt adherence only |
| Same image, broad style/lighting change | img2img | face or layout drifts | denoise changes too much |
| Replace one localized region | inpaint + feathered mask | unmasked pixels drift | edit leaks outside mask |
| Preserve pose/edges/depth | ControlNet/T2I Adapter | spatial structure is essential | geometry breaks |
| Preserve a reference subject/style | IP-Adapter/reference latent | text cannot identify the subject | face/style drifts |
| Repeat a named style/character concept | LoRA | repeated work justifies training/weight | trigger or base mismatch |

Compatibility gates:

- Match adapter/control weights to the checkpoint family (SD1.5, SDXL, Flux, etc.).
- Check that the required custom node and asset folders exist before designing a graph around them.
- Prefer native inpaint and compositing when no reference asset is installed; it is more reliable than
  asking text conditioning to preserve an unnamed source character.
- Preserve protected pixels by mask/composite, not by repeating “same face” in the prompt.
- For ComfyUI, record the exact API payload or workflow JSON, output path, seed and model filename.

Primary references: [ComfyUI inpaint examples](https://github.com/comfyanonymous/ComfyUI_examples/tree/master/inpaint),
[ComfyUI ControlNet examples](https://github.com/comfyanonymous/ComfyUI_examples/tree/master/controlnet),
and [ComfyUI IPAdapter Plus](https://github.com/cubiq/ComfyUI_IPAdapter_plus).
