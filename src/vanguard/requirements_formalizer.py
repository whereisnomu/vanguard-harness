"""Local requirements intake, independent of transport and job storage."""
import json
import re
from collections.abc import Mapping

from .redact import redact


# The insertion order defines both question and spec order. IDs are part of the intake contract.
_FIELDS = {
    "topic": ("Тема", "Какой конкретный вопрос или результат нужно проработать?"),
    "search_scope": ("Область поиска", "Где искать и чем ограничить поиск (ресурсы, версии или период)?"),
    "source_trust": ("Критерии доверия к источникам", "Кто и каким способом должен подтвердить выводы источников?"),
    "metric": ("Метрика", "Для кого и по какой метрике оцениваем результат? Что нельзя ухудшить?"),
    "comparison_method": ("Способ сравнения", "С чем сравнивать, на каких данных и как проводить замер?"),
    "utility_threshold": ("Порог полезности", "Какой минимальный результат оправдает применение решения?"),
    "adoption_target": ("Место внедрения", "На каком этапе, в каком компоненте внедрять и как проверить результат?"),
    "outcome": ("Результат", "Что конкретно должно измениться и по какому примеру примем результат?"),
    "audience": ("Пользователь", "Для кого предназначено изменение?"),
    "scope": ("Объект", "Какой скрипт, файл или набор изменений входит в задачу?"),
    "reproduction": ("Ошибка", "Как воспроизвести ошибку, что происходит сейчас и что ожидается?"),
    "constraints": ("Ограничения", "Какие ограничения необходимо соблюсти?"),
    "acceptance": ("Приёмка", "Какой сценарий и результат подтвердят выполнение?"),
    "non_goals": ("Вне задачи", "Что нужно оставить без изменений?"),
    "script_io": ("Ввод и вывод", "Приведите пример входа и ожидаемого выхода скрипта. Что делать при ошибке?"),
}
_LABELS = {label.casefold(): field for field, (label, _) in _FIELDS.items()} | dict(zip(_FIELDS, _FIELDS))

_RESEARCH = (r"^(?:исслед(?:уй(?:те)?|овать)|изуч(?:и(?:те)?|ить)|пров(?:еди(?:те)?|ести) исследование|"
             r"сдела(?:й(?:те)?|ть) обзор|най(?:ди(?:те)?|ти) (?:(?:проверенные|над[её]жные) )?(?:источники|публикации)|research|study|"
             r"най(?:ди(?:те)?|ти) (?:(?:лучшие|эффективные) )?(?:решения|подходы|методы)|"
             r"find (?:(?:verified|reliable) )?(?:sources|papers)|review the literature)(?=\W|$)")
_LOCAL = (r"^(?:причин\w*|почему|сбо\w*|ошибк\w*|баг\w*|код\w*|лог(?:и|ах|ов)?|репозитор\w*|"
          r"файл\w*|тест(?:ы|ах|ов)?|существующ\w* реализац\w*|этот|(?:whether )?this|why|the (?:code|logs?|repo|test))\b")
_COMPARE = r"^(?:сравн(?:и(?:те)?|ить)|сопостав(?:ь(?:те)?|ить)|compare|benchmark)\b"
_MEASURE = r"^(?:замер(?:ь(?:те)?|ить)|измер(?:ь(?:те)?|ить)|оцени(?:те|ть)?|measure|evaluate)\b"
_UTILITY = (r"^(?:(?:определ(?:и(?:те)?|ить)|провер(?:ь(?:те)?|ить)|выясн(?:и(?:те)?|ить)),?\s+)?"
            r"(?:стоит ли|окупится ли|имеет ли смысл|(?:determine )?whether (?:to|it is worth))\b")
_ADOPT = r"\b(?:внедр(?:и(?:те)?|ить|ять)|интегрируй(?:те)?|интегрировать|adopt|integrate|implement (?=them|it))\b"
_METHOD = (r"(?:на |при )?(?:одинаков\w+|равн\w+) (?:нагруз\w+|услови\w+|данн\w+)|"
           r"на (?:одном|том же) стенде|до и после|на (?:наборе|датасете)\b|"
           r"under (?:the )?same (?:load|conditions)|before and after|using (?:the same|a fixed)\b")
_SCOPE = (r"(?:\bискать (?:в|на|среди)|\b(?:поиск|ищи(?:те)?) (?:в|на|среди)|\bsearch (?:in|on|within))\s+"
          r"(.+?)(?=,?\s+(?:только|принимать|использовать|only|accept)\b|$)")
_TRUST = (r"\b(?:только|only|доверя(?:ть|й|йте))\s+"
          r"((?:официальн\w+|первичн\w+|рецензируем\w+|official|primary|peer-reviewed)\b.+)$")
_RESEARCH_MATERIAL = (r"\s+(?:по|на основе|using)\s+((?:официальн\w+|первичн\w+|рецензируем\w+|"
                      r"(?:the )?official|primary|peer-reviewed)\s+.+)$")
_THRESHOLD = (r"\b(?:внедр\w+|adopt|implement|integrate)\b.*?\b(?:только если|если|only if|if)\s+(.+)$")
_PLACEHOLDER = (r"\b(?:tbd|todo|n/a|не знаю|не определен[оа]?|не определён[оа]?|уточнить позже|"
                r"решим потом|не важно|как-нибудь|не знаю пока|на усмотрение)\b")
_GENERIC = (r"(?:что-нибудь|что-то|всё|все|это|там|тут|любой|любая|любые|не знаю|неважно|"
            r"без разницы|пока нет|куда-нибудь|где-нибудь|unknown|something|anything|whatever|none)")
_SLOTS = {
    "тема": "topic", "вопрос": "topic", "topic": "topic", "описание": "reproduction",
    "пользователь": "audience", "функция": "outcome", "изменения": "scope",
}
_SLOT = re.compile(r"\[\s*(" + "|".join(_SLOTS) + r")\s*\](?!\()", re.I)
_VAGUE_REQUESTS = {
    "script_io": r"(?:напиши|создай|сделай|write|create) (?:мне |a )?(?:python[- ]?)?(?:скрипт|script)"
                 r"(?: (?:для обработки данных|для автоматизации|на python|in python))?",
    "reproduction": r"(?:исправь|почини|устрани|fix) (?:ошибку|баг|(?:the )?bug)",
    "outcome": (r"(?:улучши|сделай|почини|оптимизируй|автоматизируй|improve|optimize|fix|automate)"
                r"(?: (?:это|вс[её]|скрипт|отч[её]т|код|проект|it|this|the script))?(?: лучше| быстрее)?"),
}
_FIELD_SIGNAL = {
    "topic": r"[^\W\d_]",
    "search_scope": r"[^\W\d_]|\b(?:19|20)\d{2}\b",
    "source_trust": (r"\b(?:официальн\w*|первичн\w*|рецензиру\w*|проверяем\w*|"
                     r"воспроизвод\w*|независим\w*|эксперт\w*|первоисточник\w*|автор\w*|сопровождающ\w*|верси\w*|doi|official|primary|peer.reviewed|maintainers?)\b"),
    "metric": (r"\b(?:задерж\w*|стоимост\w*|врем[яе]\w*|скорост\w*|пропускн\w*|точност\w*|"
               r"количеств\w*|число|доля|процент\w*|памят\w*|совместимост\w*|покрыти\w*|"
               r"ошиб\w*|длительност\w*|p\d{2,3}|f1|latency|throughput|accuracy|recall|precision|memory|cost|count|coverage|rps|qps|"
               r"milliseconds?|seconds?|мс|мб|гб|\w+/с)\b|\d\s*%"),
    "comparison_method": (_METHOD + r"|\b(?:a/b|эталон\w*|базов\w* верси\w*|контрольн\w* групп\w*|"
                          r"повтор\w*|прогон\w*|текущ\w+ верси\w+|baseline|control group|fixture\w*|фиксированн\w+ (?:сценари\w+|выборк\w+)|"
                          r"по (?:чек-листу|таблице)\b|(?:прогнать|запустить|run)\s+\S+)"),
    "adoption_target": r"[^\W\d_]",
}
_VAGUE_FIELD = {
    "topic": (r"(?:исследование|обзор|тема|задача|research|a topic|помог(?:и|ите)|"
              r"сдела(?:й|йте|ть)|улучш(?:и|ите|ить) проект|help(?: me)?|do it)"),
    "search_scope": r"(?:(?:искать )?везде|интернет|в интернете|в сети|онлайн|anywhere|the web)",
    "adoption_target": r"(?:(?:в |в нашу |нашу |наша )?систем[уае]|(?:the )?system|проект|в проекте|компонент|репозиторий|workflow|project)",
}
_BOUND = (r"[<>≤≥]|\b(?:не (?:менее|более|ниже|выше)|как минимум|меньше|больше|сниз\w*|"
          r"сниж\w*|уменьш\w*|выигрыш|ускор\w*|быстрее|сокращ\w*|увелич\w*|рост|состав\w*|at least|at most|reduce\w*|increase\w*)\b")
_BINARY = (r"\b(?:без регресс\w*|пройд\w* все \S+|все \S+ (?:пройд\w*|проход\w*)|"
           r"поддерж\w* \S+|no regressions?|all \S+ pass)\b")


def _match(pattern, text):
    return re.search(pattern, text, re.IGNORECASE)


def _value(text):
    if not isinstance(text, str):
        return None
    text = text.strip()
    if (not _match(r"[^\W_]", text) or _match(_PLACEHOLDER, text)
            or re.fullmatch(_GENERIC, text.rstrip(".?!").strip(), re.I)):
        return None
    return text


def _field_value(field, text):
    text = _value(text)
    if not text or _SLOT.search(text):
        return None
    # An answer is a value, not another field declaration or an unfinished list item.
    label, sep, _ = text.partition(":")
    if (sep and label.strip().casefold() in _LABELS) or _match(r"(?:[,;:]|\b(?:и|или|and|or))\s*$", text):
        return None
    sample = text.rstrip(".?!").strip()
    if re.fullmatch(_VAGUE_FIELD.get(field, r"(?!)"), sample, re.I):
        return None
    if field == "utility_threshold":
        valid = (_match(_BOUND, sample) and _match(r"\d", sample)) or _match(_BINARY, sample)
    else:
        valid = _match(_FIELD_SIGNAL.get(field, r"[^\W\d_]"), sample) or (field == "metric" and _match(_BINARY, sample))
    return text if valid else None


def _parts(request):
    """Separate field declarations from prose, so their wording cannot activate unrelated rules."""
    fields, prose, conflicts = {}, [], set()
    for part in re.split(r"[;\n]+", request):
        part = re.sub(r"^\s*(?:[-*]\s+)?", "", part).strip()
        label, sep, value = part.partition(":")
        field = _LABELS.get(label.strip().casefold()) if sep else None
        if field and value.strip().startswith('"'):
            try:
                value = json.loads(value)
            except ValueError:
                pass
        if field:
            validated = _field_value(field, value)
            if validated and fields.get(field) and fields[field] != validated:
                conflicts.add(field)
            if field not in fields or validated:
                fields[field] = validated
        elif part:
            prose.extend(re.split(r"(?<=[.!?])\s+|(?:,\s*|\s+и\s+)(?=" + _ADOPT + ")", part, flags=re.I))
    for field in conflicts:
        fields[field] = None
    return fields, prose, conflicts


def _detect(prose, kind):
    # A concrete research question can open a charter before source collection.
    # An explicit search or review must settle the evidence policy first.
    applicable = {"topic"} if kind == "research" else set()
    found = {}

    def remember(field, text):
        if value := _field_value(field, text):
            found.setdefault(field, value)

    for clause in prose:
        clause = clause.strip()
        if _match(r"\b(?:скрипт|script)\b", clause):
            io = _match(r"\b((?:чита[ею]т|принима[ею]т|reads?|takes?)\b.+)", clause)
            if io and _match(r"\b(?:stdout|выводит|печатает|записывает|prints?|writes?)\b", io[1]):
                applicable.add("script_io")
                remember("script_io", io[1])
        if re.fullmatch(r"(?:найди(?:те)?|найти|find|search)[.!?]*", clause, re.I):
            applicable.update(("topic", "search_scope"))
            continue
        if _match(r"^(?:сделай|напиши|создай|ускорь|оптимизируй|улучши|оцени|make|optimize)\b", clause):
            if _match(r"\b(?:быстрее|эффективн\w*|лучш\w*|полезн\w*|ускорь|оптимизируй|faster|optimize)\b", clause):
                applicable.update(("metric", "comparison_method"))
                if _match(r"\bполезн\w*", clause):
                    applicable.add("utility_threshold")
                if _match(r"\bскрипт\b", clause) and not _match(r"\b(?:stdin|stdout|ввод|вывод)\b", clause):
                    applicable.add("script_io")
        research = _match(_RESEARCH, clause)
        if research:
            subject = clause[research.end():].strip(" ,:–—-")
            if kind == "research" or not _match(_LOCAL, subject):
                applicable.update(("topic", "search_scope", "source_trust"))
                # Search instructions do not form part of the topic.
                subject = re.split(r",?\s+(?=(?:искать|поиск|ищи|search)\b)", subject, maxsplit=1, flags=re.I)[0]
                if material := _match(_RESEARCH_MATERIAL, subject):
                    subject = subject[:material.start()]
                    remember("search_scope", material[1])
                    remember("source_trust", material[1])
                if not _match(r"^(?:и|and)\s+(?:эффективн\w*|лучш\w*|effective|best)\s+"
                              r"(?:решения|подходы|методы|solutions)(?:[,!.?]|$)", subject):
                    remember("topic", subject)
        elif kind == "research" and not (_match(_SCOPE, clause) or _match(_TRUST, clause)):
            remember("topic", clause)
            if _match(r"\b(?:источник\w*|публикаци\w*|sources|papers)\b", clause):
                applicable.update(("search_scope", "source_trust"))

        if scope := _match(_SCOPE, clause):
            if "search_scope" in applicable or not _match(_LOCAL, scope[1]):
                applicable.update(("search_scope", "source_trust"))
                remember("search_scope", scope[1])
        if trust := _match(_TRUST, clause):
            remember("source_trust", trust[0])

        utility = _match(_UTILITY, clause)
        comparison = _match(_COMPARE, clause) and not _match(r"\b(?:на равенство|for equality)\b", clause)
        if comparison or utility:
            applicable.update(("metric", "comparison_method"))
            method = _match(_METHOD, clause)
            if method:
                remember("comparison_method", clause[method.start():])
            metric_clause = clause[:method.start()] if method else clause
            if metric := _match(r"\s(?:по|by|on the basis of)\s+(.+)$", metric_clause):
                remember("metric", metric[1])
        elif measure := _match(_MEASURE, clause):
            applicable.add("metric")
            remember("metric", clause[measure.end():])
        if utility:
            applicable.add("utility_threshold")
        adopt = _match(_ADOPT, clause) if utility else _match("^" + _ADOPT, clause)
        if adopt:
            applicable.add("adoption_target")
            if destination := _match(r"\s(?:в|во|для|into|in)\s+(.+?)(?=\s+(?:если|только если|if|only if)\b|$)",
                                     clause[adopt.end():]):
                remember("adoption_target", destination[1].strip(" ,.!?"))
            if threshold := _match(_THRESHOLD, clause):
                applicable.update(("metric", "comparison_method", "utility_threshold"))
                remember("utility_threshold", threshold[1])
    if any(_SLOTS[slot.casefold()] == "topic" for part in prose for slot in _SLOT.findall(part)):
        found.pop("topic", None)
    return applicable, found


def _accept(mapping, applicable, requirements, confirmed, errors):
    if mapping is None:
        return
    if not isinstance(mapping, Mapping) or any(not isinstance(field, str) for field in mapping):
        raise TypeError("answers must be an object keyed by string gap IDs")
    for field, value in mapping.items():
        if redact(field) != field or (isinstance(value, str) and redact(value) != value):
            raise ValueError("Уберите секреты из ответов и используйте переменные окружения")
    for field in sorted(mapping):
        if field not in _FIELDS:
            errors[field] = "unknown_id"
        elif field not in applicable or field in requirements or field in confirmed:
            errors[field] = "not_open"
        elif value := _field_value(field, mapping[field]):
            confirmed[field] = value
            errors.pop(field, None)
        else:
            errors[field] = "invalid_value"


def formalize(request: str, *, kind: str = "task", confirmed_answers: Mapping | None = None,
              answers: Mapping | None = None) -> dict:
    """Return the intake decision for a normalized user request."""
    if not isinstance(request, str):
        raise TypeError("request must be text")
    if redact(request) != request:
        raise ValueError("Уберите секреты из запроса и используйте переменные окружения")
    if kind not in ("task", "research"):
        raise ValueError("kind must be task or research")
    # Treat a reviewed session as data. Only the new task can supply requirements.
    request = request.strip()
    if kind == "task" and request.startswith("{"):
        try:
            envelope = json.loads(request)
        except ValueError:
            envelope = None
        if (isinstance(envelope, dict) and set(envelope) == {"target_task", "prior_session", "instruction"}
                and isinstance(envelope["prior_session"], dict)):
            if not isinstance(envelope["target_task"], str):
                raise ValueError("Invalid handoff target")
            request = envelope["target_task"].strip()
            if redact(request) != request:
                raise ValueError("Уберите секреты из запроса и используйте переменные окружения")
    # Client routing tags and polite introductions are not part of the task.
    request = re.sub(r"^\s*(?:(?:[@$](?:vg|vanguard-[\w-]+)|пожалуйста|please)[,:\s]+)+", "", request, flags=re.I)
    explicit, prose, conflicts = _parts(request)
    applicable, found = _detect(prose, kind)
    applicable.update(key for key, value in explicit.items() if not value)
    for clause in prose:
        applicable.update(_SLOTS[slot.casefold()] for slot in _SLOT.findall(clause))
        for field, pattern in _VAGUE_REQUESTS.items():
            if re.fullmatch(pattern, clause.strip(" .!?"), re.I):
                applicable.add(field)
        if _match(_RESEARCH, clause) and _match(r"\b(?:эффективн\w*|лучш\w*|effective|best)\b", clause):
            applicable.update(("metric", "comparison_method"))
    if not applicable and not any(_field_value("topic", clause) for clause in prose):
        applicable.add("topic")
    requirements = {field: value for field, value in explicit.items() if value is not None}
    requirements.update({field: value for field, value in found.items() if field in applicable and field not in explicit})
    confirmed, errors = {}, {}
    _accept(confirmed_answers, applicable, requirements, confirmed, errors)
    _accept(answers, applicable, requirements, confirmed, errors)
    requirements.update(confirmed)
    requirements = {field: requirements[field] for field in _FIELDS if field in requirements}
    gaps = []
    for field, (_, question) in _FIELDS.items():
        if field in applicable and field not in requirements:
            if field in conflicts:
                question = "Противоречивые значения в запросе. " + question
            gaps.append({"id": field, "question": question})
    spec_block = ""
    if not gaps and requirements:
        lines = [f"- {_FIELDS[field][0]}: {json.dumps(value, ensure_ascii=False)}"
                 for field, value in requirements.items()]
        spec_block = "## Подтверждённые требования\n\n" + "\n".join(lines)
    from .intake_workflow import STAGES, STAGE_SKILLS

    stages = STAGES if kind == "task" else ("formalize",)
    return {"status": "awaiting_requirements" if gaps else "ready", "objective": request,
            "requirements": requirements, "gaps": gaps,
            "confirmed_answers": confirmed, "answer_errors": errors, "spec_block": spec_block,
            "workflow": [{"id": stage, "skills": STAGE_SKILLS[stage]} for stage in stages]}


def require_ready(request, *, kind="task"):
    """Fail closed for direct callers without a conversation or a job store."""
    decision = formalize(request, kind=kind)
    if decision["gaps"]:
        questions = "\n".join(f"[{gap['id']}] {gap['question']}" for gap in decision["gaps"])
        raise ValueError(f"Дополните запрос строками «ID: ответ» и повторите.\n{questions}")
    return decision
