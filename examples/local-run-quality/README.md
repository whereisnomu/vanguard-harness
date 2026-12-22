# Local run quality example

This example is intentionally offline. Prepare a manifest whose `artifact`
contains `id`, integer `version`, local `path`, and its SHA-256; add the rubric
criterion IDs and a small `revision_budget`. The evaluator JSON must use the
same artifact ID/version/digest and return one structured result per criterion.

Run the contract tests:

```powershell
.venv/Scripts/python.exe -m pytest -q tests/test_quality.py
```

Run a real local pair of JSON files with:

```powershell
.venv/Scripts/python.exe -m vanguard.cli quality-evaluate .\manifest.json .\evaluator.json
```

Exit code `0` means accepted or disabled, `2` means a bounded repair is
requested, `3` means human review is required, and `4` means rejected. The
JSON is safe to persist: it contains no raw evaluator text or private artifact
path. The result always states `live_model_gate: not_verified`.

The fixture proves that the gate catches missing evidence, wrong digests,
face/eye or duplicate-limb failures, malformed evaluator output, and exhausted
revision budgets. It does not prove that a local LLM, ComfyUI workflow, or
visual critic produces correct observations. A live gate must name the
backend/model/workflow versions and include human review of false accepts and
false rejects before changing that status.
