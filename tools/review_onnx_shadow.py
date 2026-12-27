"""Summarize recent local shadow observations for human keyword review."""

import argparse
import json
import os
import re
import statistics
from collections import Counter, defaultdict, deque
from pathlib import Path

from vanguard.onnx_runner import load_skill_keywords
from vanguard.redact import redact, secrets_from_environ

STOP = set("the a an and or to for of in on with is it this that please use "
           "и или в на по из с со для к от у о это как что нужно надо пожалуйста".split())


def terms(text):
    return {word for word in re.findall(r"[^\W\d_]+", text.casefold().replace("ё", "е"))
            if len(word) >= 3 and word not in STOP}


def review(rows, keywords):
    groups = defaultdict(list)
    for row in rows:
        if row.get("status") == "ok" and isinstance(row.get("top8"), list):
            groups[row.get("keywords_sha256") or "unknown"].append(row)
    report = {}
    for digest, group in groups.items():
        recalls, tokens = [], []
        misses = defaultdict(list)
        candidates = defaultdict(Counter)
        for row in group:
            count = (row.get("planning_tokens") or {}).get("input")
            if isinstance(count, int) and not isinstance(count, bool) and count >= 0:
                tokens.append(count)
            selected = set(row.get("selected_skills") or [])
            if not selected:
                continue
            recommended = {item["skill"] for item in row["top8"] if isinstance(item, dict) and "skill" in item}
            recalls.append(len(selected & recommended) / len(selected))
            request = redact(str(row.get("request", "")), secrets_from_environ())
            for skill in selected - recommended:
                misses[skill].append(request)
                known = terms(skill + " " + " ".join(keywords.get(skill, [])))
                candidates[skill].update(terms(request) - known)
        report[digest] = {
            "observations": len(group), "labeled_plans": len(recalls),
            "selected_recall_at_8": statistics.mean(recalls) if recalls else None,
            "planning_input_tokens_median": statistics.median(tokens) if tokens else None,
            "misses": {skill: {"count": len(examples), "requests": examples,
                               "candidate_words": [word for word, n in candidates[skill].most_common(10) if n >= 2]}
                       for skill, examples in sorted(misses.items())},
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    default = os.environ.get("VANGUARD_ONNX_SHADOW_LOG", ".vanguard/logs/onnx_shadow_routing.jsonl")
    parser.add_argument("--log", type=Path, default=Path(default))
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    rows = deque(maxlen=args.limit)
    if args.log.is_file():
        with args.log.open(encoding="utf-8") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                    if isinstance(row, dict):
                        rows.append(row)
                except json.JSONDecodeError:
                    continue
    keywords, _ = load_skill_keywords()
    print(json.dumps({"recent_records": len(rows), "by_keyword_hash": review(rows, keywords)},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
