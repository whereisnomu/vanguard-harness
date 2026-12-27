from tools.benchmark_onnx_skills_experiment import body_excerpt, lexical_match, rank


def test_body_excerpt_excludes_front_matter():
    assert body_excerpt("---\nname: test\ndescription: hidden\n---\n# Body\nText", 20) == "# Body Text"


def test_lexical_matching_uses_whole_words_and_normalizes_russian():
    assert lexical_match("Проверить ВЕРСТКА", "frontend-design", ["вёрстка"])
    assert not lexical_match("contest", "tdd", ["test"])
    assert lexical_match("Please do code review", "code-review", [])


def test_hybrid_bonus_is_applied_once_per_skill():
    entries = [{"name": "code-review"}, {"name": "tdd"}]
    ranked = rank([1.0], [[0.5], [0.6]], entries, "code review and review changes",
                  {"code-review": ["review changes"]}, True)
    assert ranked[0]["skill"] == "code-review"
    assert ranked[0]["bonus"] == 0.15
