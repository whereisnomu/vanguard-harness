import json
import math
from pathlib import Path

import pytest

from vanguard.agents import make_plan
from vanguard.onnx_runner import OnnxRunner, load_skill_keywords
from vanguard.onnx_shadow import observe, record_plan


def test_missing_local_model_is_silent_and_returns_none(tmp_path):
    runner = OnnxRunner(tmp_path / "missing")
    assert runner.encode(["пример"], kind="query") is None


def test_installed_e5_encodes_locally_on_cpu():
    model = Path(".vanguard/models/multilingual-e5-small")
    if not (model / "model.onnx").is_file() or not (model / "tokenizer.json").is_file():
        pytest.skip("Pinned local E5 files are not installed")
    pytest.importorskip("onnxruntime")
    pytest.importorskip("tokenizers")
    timings = {}
    runner = OnnxRunner(model)
    query = runner.encode(["Проверь код"], kind="query", timings=timings)
    passage = runner.encode(["Review code"], kind="passage")
    assert len(query[0]) == len(passage[0]) == 384
    assert math.isclose(sum(x * x for x in query[0]), 1, abs_tol=1e-4)
    assert timings["inference_ms"] > 0


def test_installed_e5_returns_shadow_recommendations(tmp_path, monkeypatch):
    model = Path(".vanguard/models/multilingual-e5-small").resolve()
    if not (model / "model.onnx").is_file() or not (model / "tokenizer.json").is_file():
        pytest.skip("Pinned local E5 files are not installed")
    pytest.importorskip("onnxruntime")
    pytest.importorskip("tokenizers")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("VANGUARD_ONNX_SHADOW", raising=False)
    monkeypatch.setenv("VANGUARD_ONNX_MODEL_DIR", str(model))
    monkeypatch.setenv("VANGUARD_ONNX_SHADOW_LOG", str(tmp_path / "shadow.jsonl"))
    result = observe("Review the code for bugs")
    assert result["status"] == "ok"
    assert len(result["top8"]) == 8
    assert result["inference_ms"] > 0
    chosen = result["top8"][0]["skill"]
    record_plan(result, "Review code", {"tasks": [{"skills": [chosen]}]}, {"input_tokens": 12})
    row = json.loads((tmp_path / "shadow.jsonl").read_text(encoding="utf-8"))
    assert row["selected_recall_at_8"] == 1
    assert row["planning_tokens"]["input"] == 12


def test_skill_cache_survives_restart_and_invalidates_on_file_hash(tmp_path):
    class Encoder(OnnxRunner):
        def encode(self, texts, *, kind="query"):
            return [[float(len(text))] * 384 for text in texts]

    cache = tmp_path / "cache"
    first = Encoder(tmp_path, cache).skill_vectors([("review", "Review", "hash-1")])
    assert first == Encoder(tmp_path, cache).skill_vectors([("review", "Review", "hash-1")])
    Encoder.encode = lambda *args, **kwargs: None
    assert Encoder(tmp_path, cache).skill_vectors([("review", "Review", "hash-1")]) == first
    assert Encoder(tmp_path, cache).skill_vectors([("review", "Review", "hash-2")]) is None


def test_keyword_file_changes_invalidate_cached_vectors(tmp_path):
    class Encoder(OnnxRunner):
        def encode(self, texts, *, kind="query"):
            return [[float(len(text))] * 384 for text in texts]

    keywords = tmp_path / "keywords.json"
    keywords.write_text('{"review":["review"]}', encoding="utf-8")
    runner = Encoder(tmp_path, tmp_path / "cache")
    skills = [("review", "Review", "same-skill-hash")]
    first = runner.skill_vectors(skills, keyword_data=load_skill_keywords(keywords))
    keywords.write_text('{"review":["review","проверка"]}', encoding="utf-8")
    second = runner.skill_vectors(skills, keyword_data=load_skill_keywords(keywords))
    assert first != second


def test_shadow_does_not_change_planner_input_and_records_unknown_backend(tmp_path, monkeypatch):
    class Planner:
        def __init__(self):
            self.messages = None

        def complete(self, messages):
            self.messages = messages
            return {"content": json.dumps({
                "version": 1, "name": "Review", "spec": "Review changes",
                "tasks": [{"id": "review", "title": "Review", "prompt": "Review changes",
                           "classification": {"intent": "review", "domain": "software",
                                              "rationale": "Review changes", "confidence": 1,
                                              "tools": [], "unavailable": []},
                           "paths": ["src/"], "skills": ["code-review"], "checks": [["verify"]]}],
                "integration_checks": [["verify"]],
            })}, {"prompt_tokens": 42, "completion_tokens": 7, "total_tokens": 49}

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("VANGUARD_ONNX_SHADOW", raising=False)
    baseline = Planner()
    expected = make_plan(baseline, "Review changes")
    monkeypatch.setenv("VANGUARD_ONNX_SHADOW", "1")
    monkeypatch.setenv("VANGUARD_ONNX_MODEL_DIR", str(tmp_path / "missing"))
    monkeypatch.setenv("VANGUARD_ONNX_SHADOW_LOG", str(tmp_path / "shadow.jsonl"))
    shadow = Planner()
    assert make_plan(shadow, "Review changes") == expected
    assert shadow.messages == baseline.messages
    row = json.loads((tmp_path / "shadow.jsonl").read_text(encoding="utf-8"))
    assert row["status"] == "unavailable"
    assert row["selected_skills"] == ["code-review"]
    assert row["planning_tokens"] == {"input": 42, "output": 7, "total": 49}


def test_invalid_plan_preserves_error_and_records_reported_tokens(tmp_path, monkeypatch):
    class Planner:
        def complete(self, messages):
            return {"content": "invalid JSON"}, {"prompt_tokens": 15, "completion_tokens": 2}

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("VANGUARD_ONNX_SHADOW", "1")
    monkeypatch.setenv("VANGUARD_ONNX_MODEL_DIR", str(tmp_path / "missing"))
    monkeypatch.setenv("VANGUARD_ONNX_SHADOW_LOG", str(tmp_path / "shadow.jsonl"))
    with pytest.raises(json.JSONDecodeError):
        make_plan(Planner(), "Review code")
    row = json.loads((tmp_path / "shadow.jsonl").read_text(encoding="utf-8"))
    assert row["plan_status"] == "invalid"
    assert row["selected_skills"] is None
    assert row["planning_tokens"]["input"] == 15
