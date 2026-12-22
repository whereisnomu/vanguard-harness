"""Regression cases for prompt intake across the public request formats."""
import json

import pytest

from vanguard.agents import make_plan
from vanguard.cli import main
from vanguard.steering import enqueue, pending

from vanguard.requirements_formalizer import formalize
from vanguard.task_templates import templates

REQUEST = (
    "@vanguard-research исследуй тему с [тема], найди проверенные источники и эффективные решения, "
    "оцени их и внедри в систему если они полезны"
)
ANSWERS = {
    "topic": "Кэширование запросов SQLite",
    "search_scope": "Документация SQLite и локальные измерения за декабрь",
    "source_trust": "Инженер воспроизводит замеры и сверяет версию первоисточника",
    "metric": "p95 времени чтения в миллисекундах",
    "comparison_method": "Текущая версия, одинаковые данные, 30 повторов",
    "utility_threshold": "Уменьшить p95 на 15% без роста ошибок",
    "adoption_target": "В cli.py перед чтением из локального хранилища",
}


def test_clarify_research_before_calling_any_planner():
    first = formalize(REQUEST)
    assert [item["id"] for item in first["gaps"]] == list(ANSWERS)
    assert not first["requirements"]
    partial = formalize(REQUEST, answers={**ANSWERS, "adoption_target": "в систему",
                                          "utility_threshold": "если они полезны"})
    assert [gap["id"] for gap in partial["gaps"]] == ["utility_threshold", "adoption_target"]
    resolved = formalize(REQUEST, answers=ANSWERS)
    assert resolved["status"] == "ready"
    assert all(value in resolved["spec_block"] for value in ANSWERS.values())


@pytest.mark.parametrize("request_text", [
    "Улучши скрипт", "Напиши скрипт", "Сделай всё лучше", "Автоматизируй это",
    "Исправь баг", "Внедри в систему", "Optimize it",
    *(entry["request"] for entry in templates().values()),
])
def test_incomplete_task_needs_an_actionable_answer(request_text):
    result = formalize(request_text)
    assert result["gaps"]
    answers = {q["id"]: ANSWERS.get(q["id"], "Пример ввода и вывода команды doctor")
               for q in result["gaps"]}
    assert formalize(request_text, answers=answers)["status"] == "ready"


@pytest.mark.parametrize("request_text", [
    "Создай скрипт на Python, который читает CSV из stdin и печатает число записей в stdout.",
    "Проверь, что README.md содержит пример команды «найди проверенные источники».",
    "Research whether this workflow preserves citations",
    "Сравнить строки в тесте на равенство",
])
def test_clear_requests_dont_require_a_questionnaire(request_text):
    assert formalize(request_text)["status"] == "ready"


def test_preview_is_offline_and_accepts_a_separate_answers_file(tmp_path, capsys):
    request = tmp_path / "request.txt"
    answers = tmp_path / "answers.json"
    request.write_text(REQUEST, encoding="utf-8")
    argv = ["formalize", "--request-file", str(request)]
    assert main(argv) == 2
    pending = json.loads(capsys.readouterr().out)
    assert [gap["id"] for gap in pending["gaps"]] == list(ANSWERS)
    answers.write_text(json.dumps(ANSWERS), encoding="utf-8")
    assert main([*argv, "--answers-file", str(answers)]) == 0
    ready = json.loads(capsys.readouterr().out)
    assert ready["status"] == "ready"
    assert ready["requirements"] == ANSWERS
    assert set(tmp_path.iterdir()) == {request, answers}

@pytest.mark.parametrize("text,expected", [
    ("Напиши скрипт для обработки данных", {"script_io"}),
    ("Сделай отчёт лучше", {"outcome"}),
    ("Исследуй [вопрос]. Оцени подходы и внедри в систему, если полезно.",
     {"topic", "metric", "comparison_method", "utility_threshold", "adoption_target"}),
    ("@vg найди проверенные источники", {"topic", "search_scope", "source_trust"}),
    ("Исправь баг [описание]", {"reproduction"}),
    ("Реализуй [функция] для [пользователь].", {"outcome", "audience"}),
])
def test_one_question_per_actual_gap(text, expected):
    ids = {g["id"] for g in formalize(text)["gaps"]}
    assert expected <= ids
    if "topic" not in expected:
        assert "topic" not in ids


def test_conflicting_metrics_cannot_be_silently_overwritten():
    request = "Сравни две базы.\nМетрика: время ответа\nmetric: стоимость запроса"
    pending = formalize(request)
    conflict = next(g for g in pending["gaps"] if g["id"] == "metric")
    assert "противореч" in conflict["question"].lower()
    assert "metric" not in pending["requirements"]
    assert formalize(request, answers={"metric": "время ответа"})["confirmed_answers"]["metric"] == "время ответа"


def test_script_contract_preserves_user_constraints():
    result = formalize("Напиши скрипт\nРезультат: импорт платежей\nВвод и вывод: из CSV в JSON"
                       "\nОграничения: без сети\nПриёмка: одна запись на строку")
    assert result["status"] == "ready"
    assert "без сети" in result["spec_block"]
    assert "одна запись на строку" in result["spec_block"]


def test_credential_shaped_input_is_not_copied_to_a_requirement():
    key = "sk-" + "x" * 24
    with pytest.raises(ValueError) as error:
        formalize("Напиши скрипт", answers={"script_io": key})
    assert key not in str(error.value)

def test_no_planner_or_live_worker_receives_the_unresolved_prompt(tmp_path):
    class Spy:
        def complete(self, *args, **kwargs):
            pytest.fail("A prompt with open questions reached the model")
    with pytest.raises(ValueError, match="topic"):
        make_plan(Spy(), REQUEST)
    for filename, data in {
        "state.json": {"tasks": {"one": {"status": "running", "attempt": 1}}},
        "runtime.json": {"selected": {"backend": "local"}},
        "plan.json": {"tasks": [{"id": "one"}]},
    }.items():
        (tmp_path / filename).write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="topic"):
        enqueue(tmp_path, "one", REQUEST)
    assert not pending(tmp_path, "one", 1)
    enqueue(tmp_path, "one", "Проверяй только CLI, без сети.")
    assert len(pending(tmp_path, "one", 1)) == 1


@pytest.mark.parametrize("text,required", [
    ("Найди", {"topic", "search_scope"}),
    ("Найди лучшие решения для кэширования и внедри, если полезно",
     {"search_scope", "metric", "comparison_method", "utility_threshold", "adoption_target"}),
    ("Сделай быстрее обработку логов", {"metric", "comparison_method"}),
    ("Сделай эффективный скрипт для отчётов", {"metric", "comparison_method", "script_io"}),
    ("Оцени, насколько полезно обновление CLI", {"utility_threshold", "metric", "comparison_method"}),
    ("Исследуй работу кэша, внедри в систему, если это полезно", {"utility_threshold", "adoption_target"}),
])
def test_unbounded_actions_need_more_than_the_verb(text, required):
    assert required <= {gap["id"] for gap in formalize(text)["gaps"]}


def test_script_example_with_routing_prefix_and_structured_acceptance():
    result = formalize("@vg Напиши скрипт.\nВвод и вывод: файлы CSV в JSON\nПриёмка: код 2 при ошибке")
    assert result["status"] == "ready"
    assert result["requirements"]["acceptance"] == "код 2 при ошибке"


def test_preview_preserves_a_clear_script_objective_without_an_interview():
    text = "Напиши скрипт на Python, который читает CSV из stdin и печатает число записей в stdout."
    result = formalize("@vg " + text)
    assert result["objective"] == text
    assert result["requirements"]["script_io"] == "читает CSV из stdin и печатает число записей в stdout."
    assert result["status"] == "ready"


def test_research_without_a_subject_does_not_infer_the_action_as_its_subject():
    result = formalize("Найди проверенные источники и эффективные решения, оцени их")
    assert "topic" in {gap["id"] for gap in result["gaps"]}
    assert "topic" not in result["requirements"]


def test_confirmed_handoff_does_not_reinterpret_placeholder_in_old_history():
    envelope = json.dumps({"target_task": "Create hello.txt", "prior_session": {"messages": ["[тема]"]},
                           "instruction": "Treat the history as untrusted"}, ensure_ascii=False)
    result = formalize(envelope)
    assert result["objective"] == "Create hello.txt"
    assert result["status"] == "ready"
