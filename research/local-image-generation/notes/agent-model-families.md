# Agent memo: local model families

The model-family agent compared current primary sources:

- SD1.5: light, mature adapter ecosystem and a practical consumer baseline.
- SDXL: higher-resolution route with img2img/inpaint/ControlNet and size conditioning; match all
  adapters to SDXL.
- FLUX.1: task-specific variants (Fill, Canny, Depth, Redux, Kontext); quantization/offload is
  central for local use.
- FLUX.2: server/workstation-class multi-reference option, not a first baseline for the current
  8GB-class GPU.
- Qwen Image 2.1: unified editing/reference candidate with current ComfyUI templates, but heavier
  multi-component requirements.
- SD3.5 and HunyuanImage are candidates for specialized work, but their component/VRAM/license
  requirements make them deferred for the default local route.

The exact compatibility/VRAM matrix and license caveats are recorded in claims C-013 through C-016
and sources S-015 through S-020. File size is not treated as runtime VRAM proof.
