# E5 shadow routing benchmark

The 18 hand-labeled cases in `onnx_skill_routing.jsonl` cover six Russian, six English
and six mixed-language requests. Labels are illustrative references, not adjudicated
production decisions.

The first local CPU run produced macro recall@5 of **0.639** and found all reference
skills in **8/18** cases. Recall by language was 0.556 (Russian), 0.750 (English)
and 0.611 (mixed). First routing took 1746 ms including loading and index creation.
The remaining 17 calls had a median of 23.6 ms and p95 of 32.3 ms.

A second process using the persisted index produced the same recall. First routing
took 1344 ms and the remaining calls had a median of 21.0 ms and p95 of 23.9 ms.
Median query-only ONNX inference was 3.3 ms. These measurements were taken on an
AMD Ryzen 9 8945HX while other tests were running. They are indicative, not a
controlled performance comparison.

Detailed outputs are in `onnx_skill_routing_first_run.json` and
`onnx_skill_routing_cached_run.json`. Run
`python tools/benchmark_onnx_skills.py --output .vanguard/benchmarks/onnx-skills.json`
after installing the optional dependencies and model as described in
[`docs/ONNX-SHADOW.md`](../docs/ONNX-SHADOW.md).

No live LLM was used in this benchmark. It provides no estimate of planning token
savings or agreement with actual planner selections.

These are historical results from the original name-and-description index. The current
shadow router uses bilingual keywords and top-8. See
[`ONNX-ROUTING-EXPERIMENT.md`](ONNX-ROUTING-EXPERIMENT.md) for the comparison.
