"""Opt-in, local-only observations of skill routing. Never supplies planner input."""

import json
import os
import time
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from .onnx_runner import OnnxRunner, file_sha256, load_skill_keywords
from .redact import redact, secrets_from_environ


@lru_cache(maxsize=4)
def _runner(model_dir, cache_dir):
    return OnnxRunner(model_dir, cache_dir)


def observe(request):
    """Return a prediction record, or None when disabled. Failures never affect planning."""
    started = time.perf_counter()
    record = {"routing_version": "e5-keywords-top8-v1", "top8": [], "status": "unavailable",
              "onnx_ms": None, "inference_ms": None, "keywords_sha256": None}
    try:
        base = Path.cwd() / ".vanguard"
        model = Path(os.environ.get("VANGUARD_ONNX_MODEL_DIR",
                                    str(base / "models" / "multilingual-e5-small")))
        setting = os.environ.get("VANGUARD_ONNX_SHADOW")
        if setting not in (None, "1") or (setting is None and not (model / "model.onnx").is_file()):
            return None
        from . import paths, skills

        runner = _runner(str(model.resolve()), str((base / "cache" / "onnx-skills").resolve()))
        entries = skills.scan(paths.skills_dir())
        catalog = [(entry["name"], entry["description"],
                    file_sha256(Path(entry["path"]) / skills.SKILL_FILE))
                   for entry in entries if entry["valid"]]
        keyword_data = load_skill_keywords()
        record["keywords_sha256"] = keyword_data[1]
        vectors = runner.skill_vectors(catalog, keyword_data=keyword_data) if catalog else None
        timings = {}
        query = runner.encode([request], kind="query", timings=timings) if vectors is not None else None
        if query and vectors:
            scores = [(sum(a * b for a, b in zip(query[0], vector)), entry[0])
                      for entry, vector in zip(catalog, vectors)]
            scores.sort(key=lambda item: (-item[0], item[1]))
            record.update(status="ok", inference_ms=timings.get("inference_ms"),
                          top8=[{"skill": name, "score": score} for score, name in scores[:8]])
    except Exception:
        pass
    record["onnx_ms"] = round((time.perf_counter() - started) * 1000, 3)
    return record


def record_plan(observation, request, plan, usage):
    """Append redacted local telemetry, including usage for invalid returned plans."""
    if observation is None:
        return
    try:
        usage = usage or {}
        selected = (sorted({name for task in plan.get("tasks", []) for name in task.get("skills", [])})
                    if plan is not None else None)
        recommended = {item["skill"] for item in observation["top8"]}
        missed = (sorted(set(selected) - recommended)
                  if selected is not None and observation["status"] == "ok" else None)
        row = {**observation, "observed_at": datetime.now(timezone.utc).isoformat(),
               "request": redact(request, secrets_from_environ()),
               "plan_status": "valid" if plan is not None else "invalid",
               "selected_skills": selected,
               "missed_selected_skills": missed,
               "selected_recall_at_8": (len(set(selected) & recommended) / len(selected)
                                        if selected and missed is not None else None),
               "planning_tokens": {
                   "input": usage.get("prompt_tokens", usage.get("input_tokens")),
                   "output": usage.get("completion_tokens", usage.get("output_tokens")),
                   "total": usage.get("total_tokens"),
               }}
        path = Path(os.environ.get("VANGUARD_ONNX_SHADOW_LOG",
                                   str(Path.cwd() / ".vanguard" / "logs" / "onnx_shadow_routing.jsonl")))
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
    except Exception:
        pass
