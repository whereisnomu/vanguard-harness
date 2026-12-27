# Local reproduction and diagnosis

## Observations

- The attached source is `242x499`, `Format32bppArgb`, with both transparent and opaque pixels.
- The original executed graph used `ImageScaleBy(scale_by=0.625)` before `VAEEncode`.
- The original KSampler used `denoise=0.55`, `sampler_name=euler_ancestral`, 24 steps and CFG 5.
- The original graph had no mask, IPAdapter, ControlNet, reference latent or compositing node.
- The original outputs were `144x312` and fully opaque, with strong face/style drift.
- Two repair probes at scale 1.0 with DPM++ 2M Karras and denoise 0.42/0.46 produced `240x496` outputs and were visibly closer, but still left coat/harness material because the edit was not localized.
- The checkpoint metadata reports `bake_in_vae=VAE_xl`; it is treated as an SDXL-family checkpoint for compatibility planning. This is a local metadata observation, not a claim about the model's training quality.

## Interpretation

The failed result was a full-frame img2img request with conflicting signals: the latent preserved a coat while the prompt asked for a shirtless torso. Text conditioning cannot identify the source character by the phrase "same character". The correct next experiment is a torso-only inpaint graph, followed by an optional reference adapter if compatible assets can be installed without exhausting the 8GB-class GPU.

## Acceptance checks

1. output is within VAE alignment of `242x499`;
2. head/face, glasses, pose, gloves, belt and trousers remain recognizable;
3. only torso/coat region changes;
4. output remains non-explicit;
5. the prompt payload and seed are saved so the run is reproducible.
