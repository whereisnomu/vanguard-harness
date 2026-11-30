# Model and control routing

## Stable Diffusion / SDXL

Use SD1.5 when speed and mature adapters matter more than resolution. Use SDXL when the base
checkpoint and adapter assets match and the target needs richer detail; keep image dimensions and
micro-conditioning coherent with the model family. For a localized edit, inpaint is the default;
add ControlNet for pose/edges/depth or IP-Adapter for a visual reference.

## FLUX

Treat FLUX as a family of task-specific models. The official FLUX.1 repository lists separate
text-to-image, Fill, Canny, Depth, Redux and Kontext use cases. Use Fill for masked editing, Canny or
Depth for structure, Redux for variation, and Kontext for image editing when the local ComfyUI build
and VRAM can support the matching weights.

## Selection rule

`localized change -> inpaint`; `protected pose/edges -> ControlNet`; `protected visual identity/style
-> IP-Adapter/reference`; `repeatable learned concept -> LoRA`. Combine controls only when each one
protects a distinct acceptance criterion. Record base family and exact asset compatibility before
installing anything.
