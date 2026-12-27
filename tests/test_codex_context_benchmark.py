import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools import benchmark_codex_context as benchmark


def test_comparison_preserves_global_and_dependency_and_alternates_order():
    tasks, full, scoped = benchmark.fixture(3, 5)
    prompts = []

    def invoke(prompt):
        prompts.append(prompt)
        task = next(t for t in tasks if f"<id>{t['id']}</id>" in prompt)
        value = task["id"].split("-")[-1]
        return {"answer": {"global": "stable", "value": f"value-{value}", "dependency": "shared"},
                "seconds": 1, "usage": {"input_tokens": 10}}

    result = benchmark.compare(3, 5, 1, invoke)
    assert all(row["correct"] for row in result["observations"])
    assert [row["mode"] for row in result["observations"]] == [
        "full", "scoped", "scoped", "full", "full", "scoped"]
    assert len(benchmark.prompt_for(tasks[0], full)) > len(benchmark.prompt_for(tasks[0], scoped))
    assert "value-2" not in prompts[1] and "shared" in prompts[1]


def test_codex_usage_and_answer_are_parsed_without_retaining_transcripts(tmp_path, monkeypatch):
    def run(argv, **kwargs):
        assert "--no-subagents" in argv and "--sandbox" in argv and "read-only" in argv
        assert kwargs["cwd"] == tmp_path
        Path(argv[argv.index("--output-last-message") + 1]).write_text('{"value":"ok"}', encoding="utf-8")
        event = {"type": "turn.completed", "usage": {"input_tokens": 20, "cached_input_tokens": 4,
                                                    "output_tokens": 5}}
        return SimpleNamespace(returncode=0, stdout=json.dumps(event), stderr="")

    monkeypatch.setattr(benchmark.subprocess, "run", run)
    observation = benchmark.run_codex("codex", tmp_path, "synthetic")
    assert observation["answer"] == {"value": "ok"}
    assert observation["usage"] == {"input_tokens": 20, "cached_input_tokens": 4, "output_tokens": 5,
                                    "reasoning_output_tokens": None}
    assert not list(tmp_path.iterdir())


def test_failed_codex_run_does_not_count_as_success(tmp_path, monkeypatch):
    monkeypatch.setattr(benchmark.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1))
    with pytest.raises(RuntimeError, match="Codex failed"):
        benchmark.run_codex("codex", tmp_path, "synthetic")
