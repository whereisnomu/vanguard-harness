import pytest

from vanguard.requirements_formalizer import formalize


TOPIC = "Изучить режимы кэширования SQLite"
SCOPE = "Область поиска: документация SQLite 2024–2026"
TRUST = "Критерии доверия к источникам: только первичная документация с номером версии"
COMPARE = "Сравнить SQLite и PostgreSQL"
METRIC = "Метрика: p95 задержки в мс"
METHOD = "Способ сравнения: одинаковая нагрузка на одном стенде"
DECISION = "Определить, стоит ли внедрять SQLite"
THRESHOLD = "Порог полезности: снижение p95 не менее чем на 20% относительно текущей версии"
DESTINATION = "Место внедрения: локальный кэш Vanguard"


@pytest.mark.parametrize(("kind", "request_text", "field", "completion", "value"), [
    ("research", f"Исследовать; {SCOPE}; {TRUST}", "topic",
     "Тема: режимы кэширования SQLite", "режимы кэширования SQLite"),
    ("task", f"{TOPIC}; {TRUST}", "search_scope", SCOPE, "документация SQLite 2024–2026"),
    ("task", f"{TOPIC}; {SCOPE}", "source_trust", TRUST,
     "только первичная документация с номером версии"),
    ("task", f"{COMPARE}; {METHOD}", "metric", METRIC, "p95 задержки в мс"),
    ("task", f"{COMPARE}; {METRIC}", "comparison_method", METHOD,
     "одинаковая нагрузка на одном стенде"),
    ("task", f"{DECISION}; {METRIC}; {METHOD}; {DESTINATION}", "utility_threshold", THRESHOLD,
     "снижение p95 не менее чем на 20% относительно текущей версии"),
    ("task", "Внедрить SQLite", "adoption_target", DESTINATION, "локальный кэш Vanguard"),
])
def test_asks_only_for_the_applicable_missing_field(kind, request_text, field, completion, value):
    result = formalize(request_text, kind=kind)
    assert result["status"] == "awaiting_requirements"
    assert [gap["id"] for gap in result["gaps"]] == [field]
    question = result["gaps"][0]["question"]
    assert question.endswith("?") and any("а" <= char <= "я" for char in question.lower())
    assert field not in result["requirements"]
    done = formalize(f"{request_text}; {completion}", kind=kind)
    assert done["status"] == "ready"
    assert done["gaps"] == []
    assert done["requirements"][field] == value


@pytest.mark.parametrize("request_text", [
    "Исправь ошибку округления в отчёте; тест: 1.005 округляется до 1.01",
    "Investigate why the cache test fails and fix the fixture",
    "Сравниваемые значения уже рассчитаны; добавь их в отчёт без исследования",
    "Добавь поле `Порог полезности` в форму, без сравнения и поиска источников",
    "Сравнить строки в тесте на равенство",
    "Внедрить кеш в обработчик отчётов",
    f"{TOPIC}; {SCOPE}; {TRUST}",
    f"{COMPARE}; {METRIC}; {METHOD}",
])
def test_clear_requests_do_not_receive_unrelated_questions(request_text):
    result = formalize(request_text)
    assert result["status"] == "ready"
    assert result["gaps"] == []


def test_combined_request_has_stable_order_without_assumed_values():
    request_text = f"{TOPIC}; {COMPARE}; {DECISION}"
    result = formalize(request_text)
    assert [gap["id"] for gap in result["gaps"]] == [
        "search_scope", "source_trust", "metric", "comparison_method", "utility_threshold", "adoption_target",
    ]
    assert result["requirements"] == {"topic": "режимы кэширования SQLite"}
    assert result == formalize(request_text)


def test_complete_natural_language_request_retains_its_own_terms():
    request_text = (
        "Сравнить SQLite и PostgreSQL по p95 задержки в мс "
        "на одинаковой нагрузке в одном стенде"
    )
    result = formalize(request_text)
    assert result["status"] == "ready"
    assert result["requirements"]["metric"] == "p95 задержки в мс"
    assert result["requirements"]["comparison_method"] == "на одинаковой нагрузке в одном стенде"


def test_partially_answering_and_resuming_keeps_only_the_remaining_question():
    pending = formalize(COMPARE, answers={"metric": "  p95 задержки в мс  "})
    assert pending.get("confirmed_answers") == {"metric": "p95 задержки в мс"}
    assert [gap["id"] for gap in pending["gaps"]] == ["comparison_method"]
    assert pending.get("spec_block") == ""
    resumed = formalize(COMPARE, confirmed_answers=pending["confirmed_answers"])
    assert resumed == pending

    ready = formalize(COMPARE, confirmed_answers=resumed["confirmed_answers"],
                      answers={"comparison_method": "одинаковая нагрузка на одном стенде"})
    assert ready["status"] == "ready"
    assert ready["confirmed_answers"] == ready["requirements"] == {
        "metric": "p95 задержки в мс", "comparison_method": "одинаковая нагрузка на одном стенде",
    }
    assert "p95 задержки в мс" in ready["spec_block"]
    assert "одинаковая нагрузка на одном стенде" in ready["spec_block"]


@pytest.mark.parametrize("answer", [None, 42, ["p95"], " ", "...", "не знаю", "TBD", "производительность",
                                    "в обработчике отчётов", "p95 задержки и TBD", "Метрика: выше"])
def test_empty_partial_or_unsuitable_value_cannot_close_metric(answer):
    result = formalize(f"{COMPARE}; {METHOD}", answers={"metric": answer})
    assert result["status"] == "awaiting_requirements"
    assert result.get("answer_errors") == {"metric": "invalid_value"}
    assert [gap["id"] for gap in result["gaps"]] == ["metric"]
    assert result["confirmed_answers"] == {}


@pytest.mark.parametrize(("request_text", "kind", "field", "invalid"), [
    ("Исследовать", "research", "topic", "что-нибудь"),
    (TOPIC, "task", "search_scope", "искать везде"),
    (TOPIC, "task", "source_trust", "надёжные источники"),
    (COMPARE, "task", "comparison_method", "сравнить"),
    (DECISION, "task", "utility_threshold", "достаточно хорошо"),
    (DECISION, "task", "utility_threshold", "20%"),
    ("Внедрить SQLite", "task", "adoption_target", "куда-нибудь"),
])
def test_each_field_rejects_non_answers(request_text, kind, field, invalid):
    result = formalize(request_text, kind=kind, answers={field: invalid})
    assert result["status"] == "awaiting_requirements"
    assert result.get("answer_errors") == {field: "invalid_value"}
    assert field in {gap["id"] for gap in result["gaps"]}


def test_new_answers_do_not_replace_explicit_or_previously_confirmed_information():
    request_text = f"{TOPIC}; {SCOPE}; {COMPARE}"
    result = formalize(request_text, confirmed_answers={"metric": "p95 задержки в мс"}, answers={
        "metric": "p50 задержки в мс", "search_scope": "GitHub", "unknown": "answer", "adoption_target": "Vanguard",
    })
    assert result.get("answer_errors") == {
        "metric": "not_open", "search_scope": "not_open", "unknown": "unknown_id", "adoption_target": "not_open",
    }
    assert result["requirements"]["metric"] == "p95 задержки в мс"
    assert result["requirements"]["search_scope"] == "документация SQLite 2024–2026"
    assert [gap["id"] for gap in result["gaps"]] == ["source_trust", "comparison_method"]


def test_mixed_answers_preserve_valid_progress_and_recheck_restored_answers():
    result = formalize(TOPIC, answers={"search_scope": "GitHub", "source_trust": "TBD"})
    assert result.get("confirmed_answers") == {"search_scope": "GitHub"}
    assert [gap["id"] for gap in result["gaps"]] == ["source_trust"]
    restored = formalize(TOPIC, confirmed_answers={**result["confirmed_answers"], "source_trust": "TBD"})
    assert restored == result


def test_ready_spec_block_contains_explicit_information_but_no_default_requirements():
    ready = formalize(f"{TOPIC}; {SCOPE}; {TRUST}")
    assert "Подтверждённые требования" in ready.get("spec_block", "")
    assert "документация SQLite 2024–2026" in ready["spec_block"]
    assert "только первичная документация с номером версии" in ready["spec_block"]
    assert "Метрика" not in ready["spec_block"]
    assert formalize("Исправь округление в отчёте")["spec_block"] == ""


def test_research_policy_can_be_stated_in_one_sentence():
    result = formalize("Изучи кэширование SQLite по официальной документации SQLite за 2024–2026 годы")
    assert result["status"] == "ready"
    assert result["requirements"] == {
        "topic": "кэширование SQLite",
        "search_scope": "официальной документации SQLite за 2024–2026 годы",
        "source_trust": "официальной документации SQLite за 2024–2026 годы",
    }


@pytest.mark.parametrize("request_text", [
    "Исследуй причину сбоя кэша; искать в логах сервиса",
    "Найди обработчик ошибок в src/vanguard/cli.py",
    "Замерь p95 задержки в мс",
])
def test_local_diagnosis_and_single_measurement_do_not_imply_search_or_comparison(request_text):
    result = formalize(request_text)
    assert result["status"] == "ready"
    assert not {"search_scope", "source_trust", "comparison_method"} & result["requirements"].keys()


def test_unbounded_request_needs_a_topic_but_no_research_policy():
    result = formalize("Помоги")
    assert [gap["id"] for gap in result["gaps"]] == ["topic"]
    assert formalize("Помоги", answers={"topic": "исправить округление в отчёте"})["status"] == "ready"
