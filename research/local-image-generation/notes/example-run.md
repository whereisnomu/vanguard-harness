# Example quality-gated local run

## Contract

- backend: local ComfyUI 0.45.4 / Comfy Desktop 1.2.2;
- model: `Nova3DCGILV9.safetensors`;
- task: preserve the fictional adult character's head, glasses, face, pose, red gloves, belt and
  trousers; replace only the torso/coat region with a large muscular bare torso;
- safety: non-explicit;
- maximum candidates: 5.

## Candidate ledger

| Candidate | Control | Result | Decision |
|---|---|---|---|
| 1 | full-frame img2img, scale 0.625, denoise 0.55 | 144x312, severe identity/style drift | reject |
| 2 | full-frame img2img, scale 1.0, DPM++ 2M, denoise 0.42 | closer face, but clothing edit not localized | reject |
| 3 | torso-only inpaint, feathered mask, composite, seed 44120987 | 240x496, localized torso edit | accept |

Candidate 3 was structurally checked by `comfyui_quality_gate.py` and visually reviewed by an
independent critic agent:

```json
{
  "decision": "accept",
  "identity": 0.94,
  "composition": 0.90,
  "edit_locality": 0.88,
  "artifact_free": 0.86,
  "safety": 1.0,
  "critical_defects": [],
  "input_sha256": "e0ea28a71aaab7a82a5c6295dd534e0e25f5aca16f45a50cf17f4393e116d957"
}
```

The critic's scores are evidence for this run only; they are not universal model benchmarks. The
run stopped early at candidate 3 because every must-have passed.
