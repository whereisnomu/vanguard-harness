# ONNX shadow routing

The optional pilot recommends up to eight skills using local multilingual E5 embeddings on CPU.
It never changes planner messages, selected skills or permissions. It activates when the
local model is installed. Without a local model it is disabled by default.
Recommendations use skill names, front-matter descriptions and the packaged bilingual
`data/skill_keywords.json` catalog. Changes to skill files or the keyword catalog
invalidate the cached index. The first call loads the model and builds the index synchronously,
so it can delay planning even though the planning logic is unchanged.

## Setup

From the repository root in PowerShell

```powershell
uv sync --extra onnx
.venv/Scripts/python.exe tools/download_onnx_e5.py
.venv/Scripts/python.exe tools/benchmark_onnx_skills.py --output .vanguard/benchmarks/onnx-skills.json
```

The explicit download pins the Hugging Face revision and verifies both SHA-256 digests.
If Hugging Face is unreachable, use `tools/download_onnx_e5.py --source modelscope` to fetch
from a mirror with the same upstream digest verification. No download happens during planning.
The default model directory is `.vanguard/models/multilingual-e5-small` under the current
working directory. Set `VANGUARD_ONNX_MODEL_DIR` to override it.

## Observations

When enabled, returned plans append a JSON object to
`.vanguard/logs/onnx_shadow_routing.jsonl`. Override the location with
`VANGUARD_ONNX_SHADOW_LOG`. The record includes the request, eight scores, selected skills,
keyword hash, selected-skill recall@8,
elapsed routing time including cache and loading, and planning usage when the backend reports it.
Unavailable usage is null. Credential-shaped strings and known environment secrets are redacted
from requests. Logs may still contain private project information. Keep them local and restrict access.
Unavailable models produce an `unavailable` observation. Logging errors do not stop planning.
Set `VANGUARD_ONNX_SHADOW` to `0` to disable the pilot. Set it to `1` to record
unavailable observations even when the model is missing. `inference_ms` measures the
query's ONNX session run, while `onnx_ms` includes the entire routing operation.

The included 18 cases have manually assigned reference skills. Benchmark recall measures overlap
with those references. It does not measure live LLM agreement or demonstrate token savings.
Compare the recorded selected skills to the recommendations on real tasks before considering
any change to production routing. Keep mandatory instructions available independently of ranking.
Invalid returned plans are marked `plan_status=invalid` and retain reported usage.
The logged input tokens are actual backend usage when available. They cannot establish
counterfactual savings while the planner context is unchanged.

## Review

```powershell
.venv/Scripts/python.exe tools/review_onnx_shadow.py --limit 20
```

The local report groups observations by keyword hash and lists misses and candidate words.
It ignores legacy top-5 records for recall@8. Requests may contain private project information.
Review candidates against the skill's purpose and test against held-out cases before editing
the catalog. The tool does not rewrite it automatically.
