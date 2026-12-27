# Agent memo: quality-gated protocol

The quality-gate agent independently confirmed these constraints and proposed policy:

- submit ComfyUI through `POST /prompt`, then resolve `prompt_id` through `/history/{prompt_id}`
  before deciding whether a retry is safe;
- preserve an immutable run envelope containing backend, model reference/hash, workflow/config hash,
  prompt, dimensions, sampler, dtype, device, seed and protocol version;
- record output, workflow/config and manifest hashes;
- use a read-only visual critic that returns strict JSON with decision, alignment, composition,
  artifact score, defects and input SHA-256;
- treat `uncertain`, invalid critic JSON, timeout, OOM or hash mismatch as rejection;
- accept only when all deterministic gates and every must-have visual criterion pass;
- seed replay is a same-runtime guarantee only, not a promise across hardware or library versions.

The memo's API/documentation sources are recorded as S-010 through S-014 and claims C-008 through
C-012. Thresholds remain project heuristics and need calibration; they are not universal model
facts.
