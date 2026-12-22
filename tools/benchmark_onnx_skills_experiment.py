"""Compare experimental skill indexes without changing the live shadow router."""

import argparse
import json
import re
import statistics
import time
from pathlib import Path

from vanguard.onnx_runner import OnnxRunner, load_skill_keywords
from vanguard.paths import skills_dir
from vanguard.skills import SKILL_FILE, scan

ROOT = Path(__file__).resolve().parents[1]
BONUS = 0.15
WINDOWS = (5, 8, 10)


def words(text):
    return " ".join(re.findall(r"[^\W_]+", text.casefold().replace("ё", "е")))


def lexical_match(request, name, keywords):
    query = " " + words(request) + " "
    return any(phrase and (" " + phrase + " ") in query
               for term in (name, *keywords) if (phrase := words(term)))


def body_excerpt(text, limit=250):
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if end is not None:
            lines = lines[end + 1:]
    return " ".join(" ".join(lines).split())[:limit]


def rank(query_vector, vectors, entries, request, keywords, hybrid):
    scores = []
    for entry, vector in zip(entries, vectors):
        name = entry["name"]
        semantic = sum(a * b for a, b in zip(query_vector, vector))
        bonus = BONUS if hybrid and lexical_match(request, name, keywords.get(name, [])) else 0
        scores.append({"skill": name, "score": semantic + bonus, "bonus": bonus})
    return sorted(scores, key=lambda item: (-item["score"], item["skill"]))


def summarize(rows, variants):
    result = {}
    for variant in variants:
        result[variant] = {}
        for k in WINDOWS:
            def metrics(group):
                recalls, precisions, complete = [], [], 0
                for row in group:
                    gold = set(row["expected"])
                    hits = len(gold & {x["skill"] for x in row["rankings"][variant][:k]})
                    recalls.append(hits / len(gold))
                    precisions.append(hits / k)
                    complete += hits == len(gold)
                return {"macro_recall": statistics.mean(recalls),
                        "precision": statistics.mean(precisions),
                        "all_hit": complete, "cases": len(group)}

            result[variant][str(k)] = {
                "all": metrics(rows),
                "by_language": {language: metrics([r for r in rows if r["language"] == language])
                                for language in sorted({r["language"] for r in rows})}}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=ROOT / ".vanguard/models/multilingual-e5-small")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    keywords, _ = load_skill_keywords()
    entries = [entry for entry in scan(skills_dir()) if entry["valid"]]
    names = {entry["name"] for entry in entries}
    if names != set(keywords):
        raise SystemExit("Keyword catalog and installed skills differ.")
    base = [entry["name"] + ": " + entry["description"] for entry in entries]
    excerpts = [body_excerpt((Path(entry["path"]) / SKILL_FILE).read_text(encoding="utf-8-sig"))
                for entry in entries]
    tags = [", ".join(keywords[entry["name"]]) for entry in entries]
    texts = {"base": base,
             "body": [a + " " + b for a, b in zip(base, excerpts)],
             "keywords": [a + " " + b for a, b in zip(base, tags)],
             "rich": [a + " " + b + " " + c for a, b, c in zip(base, excerpts, tags)]}
    runner = OnnxRunner(args.model_dir)
    indexes = {name: runner.encode(values, kind="passage") for name, values in texts.items()}
    if any(vectors is None for vectors in indexes.values()):
        raise SystemExit("ONNX unavailable. Install the pinned local E5 model.")
    variants = {"base": ("base", False), "body": ("body", False),
                "keywords": ("keywords", False), "rich": ("rich", False),
                "base_hybrid": ("base", True), "rich_hybrid": ("rich", True)}
    report = {"bonus": BONUS, "windows": WINDOWS, "datasets": {}}
    for dataset, filename in (("original", "onnx_skill_routing.jsonl"),
                              ("holdout", "onnx_skill_routing_holdout.jsonl")):
        rows = []
        for line in (ROOT / "benchmarks" / filename).read_text(encoding="utf-8").splitlines():
            case = json.loads(line)
            gold = set(case["skills"])
            if not gold or not gold <= names:
                raise SystemExit("Invalid reference skills.")
            started = time.perf_counter()
            query = runner.encode([case["request"]], kind="query")
            if query is None:
                raise SystemExit("Query encoding failed.")
            rankings = {name: rank(query[0], indexes[index], entries, case["request"], keywords, hybrid)[:10]
                        for name, (index, hybrid) in variants.items()}
            rows.append({"language": case["language"], "request": case["request"],
                         "expected": sorted(gold), "rankings": rankings,
                         "query_and_ranking_ms": round((time.perf_counter() - started) * 1000, 3)})
        report["datasets"][dataset] = {"summary": summarize(rows, variants), "cases": rows}
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for dataset, result in report["datasets"].items():
        print(dataset)
        for variant, metrics in result["summary"].items():
            print(variant, " ".join(f"@{k}={metrics[str(k)]['all']['macro_recall']:.3f}" for k in WINDOWS))


if __name__ == "__main__":
    main()
