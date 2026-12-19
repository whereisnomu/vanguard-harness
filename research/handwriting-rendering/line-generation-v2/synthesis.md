# Local line-generation shortlist

Review date 2026-12-19. Source and claim records are in `sources.jsonl` and `claims.jsonl`. This is a source review and local capability check, with no neural inference or training performed.

## Candidates

| Approach | Conditioning and output | Script evidence | Availability and licensing | Limitations |
| --- | --- | --- | --- | --- |
| DiffInk (LE-C1–C4) | Text plus a reference trajectory to a complete online pen sequence. InkVAE decodes the latent line. | Chinese and English experiments; Cyrillic and mathematical layout remain unverified. | Code published under MIT; authors state weights follow CASIA terms. External weights are linked, not downloaded or loaded. | Training reported on four A6000 GPUs. Inference latency and local device compatibility unmeasured. Random sampling needs explicit seed and sampler settings. |
| Graves RNN (LE-C5–C6) | Autoregressive pen movement sequence conditioned on text, with optional real trajectory prefix for style. Full lines can be generated sequentially. | IAM English examples; no demonstrated Cyrillic support in the reviewed paper. | Paper available; no runnable implementation or weights verified in this checkout. Paper access does not grant model or code rights. | Sequential generation can accumulate errors; priming works less well on unseen data in the authors' examples. Sampling bias changes diversity. |
| DiffusionPen (LE-C7–C8) | Few-shot offline image generation; repository describes paragraph sampling. No true pen timing or pressure output. | IAM English evaluation; Cyrillic and formula support unverified. | Official code labeled MIT. IAM weights and Stable Diffusion components are external; review each license before use. | Useful image-only comparator. Image correctness and word assembly need independent checks. |

## Local evidence and decision

The project virtual environment reported no importable torch, diffusers or tensorflow in a read-only module-presence check. The nvidia-smi command was present on PATH; no GPU capacity, driver compatibility or model execution was verified. No weights or dependencies were installed or downloaded. These observations apply to this environment at review time and do not establish availability elsewhere.

Prioritize DiffInk as a research candidate for line trajectories, and the Graves RNN as a distinct sequential baseline if a reviewed implementation and compatible weights become available. Treat DiffusionPen as an optional image comparator. None is eligible for a real neural quality claim until code, weights, dataset permissions and offline execution are verified. No candidate is assumed to support Russian or mathematics.

## Benchmark adapter contract

Use a frozen synthetic text line, fixed seed, explicit candidate ID, reference type (synthetic trajectory or synthetic image), dimensions and output type. Record version and sampler settings, elapsed time excluding and including loading separately, and whether the output is a trajectory or raster. Compare text fidelity, clipping and layout against the unchanged renderer; report unavailable evidence separately. Test Cyrillic pairs, repeated letters and equations with human review before claiming script support. Use a held-out local corpus only under a separately controlled human workflow. A fixed seed does not guarantee bitwise equality across hardware or library versions.
