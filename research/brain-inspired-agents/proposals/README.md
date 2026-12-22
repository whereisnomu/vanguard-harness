# Knowledge-base proposals

Only reviewed proposals are copied to the shared KB.

## Frozen pilot benchmark

`benchmark-manifest.json` binds the scenario set and prompt template to their SHA-256
digests. Fixture evidence records are local synthetic artifacts and must resolve inside
`proposals/`. The validator checks frozen scenario inputs and their project scope, prompt
enumeration and definitions for uncertainty modes, the exact structured `evidence_refs`
shape, supplied evidence references, context project IDs, provider/model routing, review
status, repeat coverage, and reported latency.
Provider-unavailable arms may be recorded once without being treated as model measurements.
The Codex Sol arm is the baseline for same-provider Luna candidates; Bedrock Luna arms are
availability-only, and the verifier rejects measured outcomes for them. Decision policy stays
pilot-only.

Run the local contract checks from the repository root:

```powershell
.venv/Scripts/python.exe -m pytest -q research/brain-inspired-agents/proposals/test_verify_benchmark.py
.venv/Scripts/python.exe research/brain-inspired-agents/proposals/verify_benchmark.py
```

The 60-second limit is checked against reported per-result latency; the caller must also
enforce a process timeout. Live evidence references are project-scoped but are not
dereferenced by this fixture validator. A passing fixture is not a model-quality result.
Live arms remain unavailable or pilot-only until their route and model version are
confirmed and each measured arm covers every scenario with the manifest's minimum repeats.
