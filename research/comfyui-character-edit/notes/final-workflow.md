# Accepted local workflow: torso-only inpaint

## Graph

`LoadImage -> ImageScale(240x496,lanczos) -> InpaintModelConditioning -> KSampler -> VAEDecode -> ImageCompositeMasked -> SaveImage`

Mask branch: `SolidMask(240x496, value 0)` plus three white rectangles combined with `MaskComposite(add)`:

- main torso: `150x165` at `(45,90)`;
- upper chest: `140x70` at `(50,75)`;
- lower torso: `130x50` at `(55,210)`;
- `FeatherMask` margins: `8` on all sides.

The decoded image is composited over the aligned source using this mask, so unmasked head, gloves,
belt and legs come from the original image.

## Accepted parameters

- checkpoint: `Nova3DCGILV9.safetensors`;
- seed: `44120987` (fixed);
- steps: `30`;
- CFG: `4.0`;
- sampler: `dpmpp_2m`;
- scheduler: `karras`;
- denoise: `0.62`;
- `InpaintModelConditioning.noise_mask=true`;
- output: `Nova3DCGILV9_TorsoInpaint_00003_.png`, `240x496`.

## Accepted prompt

```text
adult male Medic-like character, preserve the exact source head, bald scalp, square glasses, strong jaw, same pose and proportions, preserve red gloves, black belt and dark trousers, in the masked torso area: completely bare muscular male torso, broad shoulders, huge pectorals, defined abdomen, powerful natural anatomy, shirtless fitness poster, soft semi-realistic 2.5D game-render illustration, warm balanced light, clean face, non-explicit
```

## Reproducibility evidence

The replay generated `Nova3DCGILV9_TorsoInpaint_00003_.png` with SHA-256
`E0EA28A71AAAB7A82A5C6295DD534E0E25F5ACA16F45A50CF17F4393E116D957`, exactly matching the first
accepted `Nova3DCGILV9_TorsoInpaint_00001_.png`. A different seed (`44120988`) produced a rejected
variant with head/background drift, so the accepted seed is pinned.

## Acceptance result

- face/head/glasses: preserved;
- pose and full-body composition: preserved;
- red gloves, belt and trousers: preserved;
- torso: visibly replaced by a large muscular bare torso;
- explicitness: non-explicit;
- output size: VAE-aligned and reproducible;
- alpha: still not preserved by SaveImage; the output is intended for the existing black-background
  presentation. Restoring original alpha is a separate postprocess if needed.
