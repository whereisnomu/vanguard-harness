from tools.review_onnx_shadow import review


def test_review_separates_keyword_versions_and_ignores_legacy_records():
    rows = [
        {"status": "ok", "keywords_sha256": "a", "request": "Проверь отладку",
         "selected_skills": ["diagnosing-bugs"], "top8": [{"skill": "tdd"}],
         "planning_tokens": {"input": 100}},
        {"status": "ok", "keywords_sha256": "b", "request": "Review",
         "selected_skills": ["code-review"], "top8": [{"skill": "code-review"}]},
        {"status": "ok", "top5": [], "selected_skills": ["legacy"]},
    ]
    result = review(rows, {})
    assert set(result) == {"a", "b"}
    assert result["a"]["selected_recall_at_8"] == 0
    assert result["a"]["planning_input_tokens_median"] == 100
    assert result["b"]["selected_recall_at_8"] == 1
