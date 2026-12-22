# Local fixture results

Run date: 2026-11-30. Command:

```powershell
.venv/Scripts/python.exe research/osint-search-methods/fixtures/async_vision_fixture.py
```

Observed on the local machine:

```json
{
  "serial_seconds": 0.2761,
  "bounded_seconds": 0.0837,
  "speedup": 3.3,
  "same_branch_results": true,
  "unique_sources_after_dedup": 5,
  "cancellation_observed": true,
  "visual_valid_fixture": {
    "status": "reviewable",
    "independent_checks": ["geolocation", "reverse_image"],
    "confidence": "medium"
  },
  "visual_model_only_fixture": {
    "status": "rejected",
    "reason": "model_only_evidence"
  },
  "provenance_chain_closed": true
}
```

## Interpretation

Bounded `TaskGroup`/`Semaphore` improved throughput for independent synthetic branches while
preserving results and cancellation. Across two local runs the observed speedup was 3.3x–4.2x; this
is a concurrency result, not evidence of improved factual quality. The visual fixture accepts a
reviewable record only when independent checks exist and rejects a high-confidence model-only guess.
The provenance fixture keeps a closed source -> observation -> claim chain.

## Decision

Adopt the fixture as a durable regression/teaching artifact. Defer a production async collector and
vision runtime until Vanguard has a public fetch/asset boundary, real task-family baseline, rate-limit
policy and a reviewed privacy gate.
