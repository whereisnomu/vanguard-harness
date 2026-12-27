"""Measure local shadow routing against the manually labeled skill benchmark."""

import argparse
import json
import math
import os
import statistics
from pathlib import Path

from vanguard.onnx_shadow import observe


def percentile95(values):
    return sorted(values)[math.ceil(len(values) * 0.95) - 1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path("benchmarks/onnx_skill_routing.jsonl"))
    parser.add_argument("--model-dir", type=Path, default=Path(".vanguard/models/multilingual-e5-small"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    os.environ["VANGUARD_ONNX_SHADOW"] = "1"
    os.environ["VANGUARD_ONNX_MODEL_DIR"] = str(args.model_dir.resolve())
    rows = []
    for line in args.dataset.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        case = json.loads(line)
        observation = observe(case["request"])
        if observation["status"] != "ok":
            raise SystemExit("ONNX unavailable. Install the onnx extra and download the pinned model.")
        predicted = [item["skill"] for item in observation["top8"]]
        gold = set(case["skills"])
        if not gold:
            raise SystemExit("Every case needs at least one reference skill.")
        rows.append({"language": case["language"], "request": case["request"],
                     "expected": sorted(gold), "top8": observation["top8"],
                     "recall_at_5": len(gold.intersection(predicted[:5])) / len(gold),
                     "recall_at_8": len(gold.intersection(predicted)) / len(gold),
                     "onnx_ms": observation["onnx_ms"], "inference_ms": observation["inference_ms"]})
    if not rows:
        raise SystemExit("Benchmark is empty.")
    times = [row["onnx_ms"] for row in rows]
    warm = times[1:] or times
    inference = [row["inference_ms"] for row in rows if row["inference_ms"] is not None]
    summary = {"cases": len(rows), "macro_recall_at_5": statistics.mean(r["recall_at_5"] for r in rows),
               "macro_recall_at_8": statistics.mean(r["recall_at_8"] for r in rows),
               "all_skills_hit": sum(r["recall_at_5"] == 1 for r in rows),
               "all_skills_hit_at_8": sum(r["recall_at_8"] == 1 for r in rows),
               "first_ms": times[0], "median_ms": statistics.median(times),
               "p95_ms": percentile95(times), "warm_median_ms": statistics.median(warm),
               "warm_p95_ms": percentile95(warm),
               "query_inference_median_ms": statistics.median(inference) if inference else None}
    result = {"summary": summary, "cases": rows}
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
