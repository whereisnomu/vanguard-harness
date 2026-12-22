# Synthesis

No findings recorded yet.
# Brain-inspired agents: synthesis and Vanguard decision

Дата исследования: 2026-11-28. Это инженерный перенос наблюдаемых функций, а не утверждение,
что harness «копирует мозг». Источники и атомарные выводы находятся в `sources.jsonl` и
`claims.jsonl`; спорные идеи сохраняются как гипотезы, а не как доверенные правила.

## Что подтверждено достаточно хорошо

1. **Эпизодическая запись и более медленная консолидация — разные операции.** Исследования
   описывают быстрый контекстный эпизодический след, последующую реактивацию и постепенную
   стабилизацию/обобщение. Полезная абстракция для harness: неизменяемое событие с контекстом,
   затем отдельная, проверяемая семантическая запись. Основание: C-002, C-003.
2. **Replay не равен простому копированию истории.** Он зависит от состояния, задачи и
   ценности; литература прямо отмечает методологические споры и несколько возможных функций.
   Поэтому replay в software должен быть выборочным, ограниченным и сохранять конфликтующие
   свидетельства. Основание: C-001, C-003.
3. **Контроль — это gating и смена режима.** PFC-сети связаны с удержанием правил,
   обновлением рабочей памяти и когнитивным контролем; базальные ганглии — с выбором и
   чанкингом последовательностей. Нейромодуляторные системы взаимодействуют, поэтому в коде
   безопаснее иметь явные режимы `execute`, `gather_evidence`, `review`, `escalate`, чем
   называть один коэффициент «дофамином». Основание: C-004, C-005, C-006.
4. **Уверенность должна быть калибрована результатом.** Confidence полезна для выбора
   следующего действия, но измерения зависят от точности и смещений. При дорогой ошибке
   abstain/review может быть лучше угадывания. Основание: C-007, C-008.
5. **Replay полезен как инженерная гипотеза, не как лицензия на самоизменение.** В continual
   learning он уменьшает забывание на отдельных задачах, но результаты зависят от метода и
   бенчмарка. Агентный preprint `Hippo` интересен для пилота, но не достаточен для базовой
   архитектуры. Основание: C-009, C-010.

## Решения для Vanguard

| Идея | Решение | Почему | Проверка |
|---|---|---|---|
| Контекстные cues памяти | **Внедрить сейчас** | Дешёвая, обратимая операция; улучшает поиск без изменения фактов и evidence gate | Тест на перестановку слов, project scope, пустой запрос и лимит результатов |
| Raw event → reviewed lesson | **Закрепить как архитектурное правило** | Разделяет эпизод, вывод и доверенную память; соответствует существующему review-only learning | Проверить, что proposal не попадает в память без явного approve |
| Offline replay/consolidation | **Пилотировать после базовой метрики** | Есть инженерные результаты, но replay и конфликтная интеграция неоднозначны | Сравнить baseline и replay на повторяющихся задачах; измерить pass rate, recovery, stale/conflict rate |
| Uncertainty mode switch | **Пилотировать в policy layer** | Поддерживает gather/review/escalate без биологической мистификации | Calibration/ECE, coverage at abstain, false escalation, cost and latency |
| Literal neurotransmitter knobs | **Отклонить** | Нет корректного one-to-one соответствия; опасно скрывает policy | Не добавлять API, названия или память, делающие такую аналогию фактом |
| Свободное переписывание trusted rules/model weights | **Отклонить** | Противоречит review gate, provenance и rollback | Проверка diff/approval и отсутствие автоматической записи в trusted memory |

## Реализационный срез

Первый срез — cue-aware recall в существующей `Memory.search`: сначала точное совпадение
фразы, затем детерминированное совпадение всех значимых токенов без требования того же порядка.
Проектная изоляция, evidence requirement, лимит и порядок новых записей сохраняются. Это
не semantic embedding и не генеративная память: поведение детерминировано, объяснимо и легко
откатывается.

Второй срез — не код, а спецификация безопасной консолидации: worker может собрать
повторяющиеся события и сформировать proposal с `evidence`, `applicability`, `conflicts` и
`rollback`; только человек переводит его в project memory. Existing `learning.py` уже
содержит важный review gate, поэтому его не ослабляем.

## Что измерять дальше

- retrieval: hit@k, ложные совпадения, latency и доля запросов с полезным cue;
- execution: pass rate, число повторных попыток, время до recovery;
- uncertainty: calibration error, coverage после abstain, false escalation;
- memory hygiene: stale/conflicting proposals, доля approved/rejected, отсутствие cross-project leakage;
- стоимость: токены, wall time и число вызовов backend.

Никакие результаты этого исследования не меняют доверенные правила автоматически. Следующий
эксперимент должен иметь baseline, фиксированный набор задач, явный rollback и отдельную
приёмку внешним контроллером.

## Model routing and one-day pilot

Hermes documentation separates the OpenAI Codex route from AWS Bedrock. Codex lists GPT-6.2
Astra/Sol and `gpt-6-sol` as its fallback, while the Bedrock table lists
`openai.gpt-6-luna` and `openai.gpt-5.6-luna` [C-017]. Therefore “GPT Luna 5/6” is not a
single interchangeable provider setting: the provider, model ID, credentials, region, runtime
version and route must be recorded in the benchmark manifest.

The current environment has a confirmed Hermes OpenAI Codex credential but no AWS CLI and no
AWS/BEDROCK credential environment names. The Bedrock Luna arm is consequently classified
`provider-unavailable`; the Codex arm remains separately classified `timeout`/`provider-unavailable`
after the bounded observations. Neither result is a model-quality score.

The frozen fixture contract now contains five scenarios: reordered cues, stale evidence,
unknown side effects, cross-project context and memory promotion. The manifest binds an external
scenario set and prompt template to real SHA-256 digests, declares a same-provider Codex baseline
and candidates, and keeps Bedrock arms availability-only. The verifier checks each arm's route,
model and result version; scenario action and uncertainty mode; project-scoped evidence; explicit
review status; three repeats per scenario for measured live arms; and the reported 60-second
per-result latency bound. Fixture evidence is dereferenced inside `proposals/`; live evidence
references remain opaque and require a controller check. Provider-unavailable arms are recorded
without being counted as model measurements. The fixture/controller output remains synthetic and
`live_quality_claims_allowed` stays false.

Sixteen focused validator tests now cover valid fixtures, route mismatches, cross-project
evidence/context, review bypass, incomplete repeats, latency limits, unavailable routes and frozen
input hashes. Availability-only arms reject measured outcomes. The local contract is suitable for
fixtures and a future bounded same-provider pilot;
live comparison remains closed until route, region, model version and permission are confirmed.
The caller must enforce a process timeout in addition to checking reported latency.

Two independent model-specific reviews reached the same bounded conclusion: GPT-5.6 Luna and
GPT-6 Luna are `unavailable` in the current environment and `pilot-only` after a permitted
Bedrock setup. Neither review claimed live capability, latency, calibration, recovery, or cost;
both explicitly separated fixture/controller evidence from model evidence. The notes are
`notes/model-luna-5.6-agent.md` and `notes/model-luna-6-agent.md`.

Bedrock is not a hard architectural dependency. Two candidate profiles now cover a non-Bedrock
experiment through the existing `openai-codex` OAuth (`hermes_luna_5_codex` and
`hermes_luna_6_codex`), but they remain catalog-gated and unverified. A direct `openai-api` route
is also possible with a separately managed API key. Neither route may silently substitute a
different model; readiness must be proven by a bounded smoke test. The first such smoke ended in
`timeout` for both candidate IDs after 45 seconds, so non-Bedrock availability is still unproven
and the result is not a semantic-quality score.
