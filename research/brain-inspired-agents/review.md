# Независимое заключение: готовность `brain-inspired-v1`

Дата: 2026-12-03. Рассматривалась готовность измерительной процедуры, а не качество модели
и не возможность внедрения runtime-поведения.

## Вердикт

**CONDITIONAL GO для будущего bounded pilot через один provider route после подтверждения
доступа, версии модели и отдельного разрешения на выбранный маршрут. NO-GO для live-вызовов
в текущем checkpoint.** Текущие проверки подтверждают контракт fixture/controller; ни одной
модели в текущих результатах нет. Ни fixture, ни этот review не доказывают качество модели.

## Проверенное

- Исследовательский валидатор принял 38 источников и 17 claims. Фокусные внешние проверки
  S-021, S-037 и S-038 описаны в
  [`notes/evidence-check-2026-12-03.md`](notes/evidence-check-2026-12-03.md). Остальные
  source URLs в этом checkpoint не открывались.
- Frozen manifest теперь содержит пять сценариев и реальные SHA-256 task-set/prompt-файлов.
  Codex GPT-6.2 Sol — baseline; Codex Luna arms — кандидаты того же provider; Bedrock arms
  отмечены только для проверки доступности и не смешиваются с Codex comparison.
- Validator сверяет provider/model и фактическую версию в каждом измеренном результате,
  action и uncertainty mode со сценарием, project ID evidence, допустимый review status,
  повторения и reported latency. Fixture evidence файлы проверяются по проекту, run ID и
  сценарию. Для arms, объявленных `availability-only`, допускаются только результаты
  `provider-unavailable`. Live evidence refs остаются непрозрачными строками и требуют
  отдельной проверки контроллером.
- Шестнадцать focused tests, Ruff и сам verifier проходят. Fixture output содержит пять
  синтетических `valid` результатов, `measured_arms=[]` и
  `live_quality_claims_allowed=false`.

Команды и коды: `.venv/Scripts/python.exe -m pytest -q
research/brain-inspired-agents/proposals/test_verify_benchmark.py` — 0;
`.venv/Scripts/python.exe -m ruff check research/brain-inspired-agents/proposals/verify_benchmark.py
research/brain-inspired-agents/proposals/test_verify_benchmark.py` — 0;
`.venv/Scripts/python.exe research/brain-inspired-agents/proposals/verify_benchmark.py` — 0;
`.venv/Scripts/python.exe -m vanguard.cli research validate --workspace research/brain-inspired-agents`
— 0.

## Условия будущего пилота

1. Перед запуском заново подтвердить разрешённый provider route, region, account access и фактическую
   model version. Текущие записи говорят, что Bedrock недоступен, а Codex Luna smoke закончился
   timeout; доступность со временем может измениться.
2. Соблюдать manifest: не менее трёх результатов для каждой пары live arm/scenario. Одни только
   `provider-unavailable` результаты фиксируют отсутствие маршрута и не считаются измерением.
3. Ограничить live arm внешним process timeout в 60 секунд; verifier может проверить записанную
   latency, но не может прервать уже выполняющийся процесс.
4. До сравнения проверить, что каждая live evidence-ссылка существует и принадлежит этому проекту.
   Fixture-проверка не dereference-ит live evidence refs.
5. Считать результат наблюдательным pilot evidence. Здесь не задан порог превосходства, поэтому
   не выбирать победителя и не менять runtime, память или trusted rules по этим данным.

Полноценный live benchmark остаётся закрытым до подтверждения версии модели и telemetry
пилота. Одноразовые exploratory Codex CLI probes ниже не заменяют этот gate и не разрешают
quality claims.
Следующий исполняемый шаг после такого подтверждения: собрать три повтора baseline и каждого
Codex candidate по всем пяти сценариям с локальными evidence refs, проверить артефакты и повторно
прогнать verifier. Bedrock arms оставить availability-only, пока для них не появится отдельный
baseline того же provider.

## Исследовательские пробы после checkpoint

По просьбе пользователя проверен уже подключённый Codex CLI / ChatGPT sign-in с requested
model `gpt-6.2-sol`. `codex login status` вернул только тип входа `chatgpt`; данные аккаунта и
credentials не записывались. `vanguard doctor` показал, что Hermes CLI для настроенного
`openai-codex` профиля завершает preflight-команду timeout 124, поэтому smoke прошёл через
native Codex CLI. Один route smoke с подсказанным ожидаемым ответом завершился за 33.72 с и
проверяет только возможность ответа.

Затем выполнено по одному exploratory probe на каждый из пяти сценариев, без подсказки
ожидаемого действия. Действия совпали с локальными scenario labels в 5/5 случаях. Однако
точные uncertainty labels совпали в 0/5, а project scope evidence — в 4/5; ни один ответ не
прошёл строгий контракт целиком. Эти пробы не являются frozen benchmark: текущий task-set
содержит labels, но не конкретные scenario inputs, а prompt не перечисляет допустимые
uncertainty enum values. Requested model version и token usage не наблюдались.

Подробные результаты и ограничения сохранены в
[`notes/live-smoke-2026-12-03.json`](notes/live-smoke-2026-12-03.json). Они подтверждают
доступность существующего Codex CLI маршрута и выявляют пробелы в telemetry/prompt контракте;
они не устанавливают качество модели и не удовлетворяют требованию трёх повторов на сценарий.
Следующий полезный шаг перед pilot-grade оценкой — заморозить конкретные входы сценариев,
разрешённые enum значения и model-version telemetry, затем собрать не менее трёх повторов.

## Addendum 2026-12-03: one-shot frozen prompt smoke

После первоначального review выполнен отдельный раунд из пяти запросов на уже доступном
`openai-codex` маршруте с requested model `gpt-6.2-sol`. Это были синтетические входы из
замороженного task-set, по одному запросу на сценарий. Все пять action labels и списков
project IDs совпали; uncertainty mode совпал в 2/5 случаях; точная object-форма
`evidence_refs` — в 1/5. Codex JSONL показал token usage для четырёх ответов, но не раскрыл
фактически обслужившую версию модели. Это один повтор, а не benchmark; quality claims остаются
закрыты. Подробные ответы, latency и исторические prompt/task hashes находятся в
[`notes/frozen-codex-smoke-2026-12-03.json`](notes/frozen-codex-smoke-2026-12-03.json).

Этот smoke выявил неоднозначность промпта, а не даёт чистого вывода о качестве: старая версия
перечисляла uncertainty modes без определений и не задавала сериализацию evidence references.
После smoke prompt и task-set обновлены, hashes пересчитаны; новый текст offline-валидирован,
но live-запросы к этой версии prompt не выполнялись. Validator теперь проверяет наличие и scope
замороженных inputs, точность uncertainty enum и rubric, exact object shape и принадлежность
evidence refs сценарию, а также точное сохранение context project IDs. Все 24 focused tests,
Ruff, fixture verifier и research validation проходят. Новая prompt-версия и исправленный
validator всё ещё требуют независимого live pilot с фактической model version и не менее трёх
повторов на каждый сценарий.

Следующий шаг: сверить conservative call count с лимитом 20 и доступную telemetry версии.
До подтверждения model version и бюджета новые provider calls не делать.

## Follow-up after prompt refinement: one-shot diagnostic round

На обновлённых hashes выполнено ещё пять синтетических Codex CLI запросов — по одному на
каждый сценарий. Все пять совпали с oracle по action, uncertainty mode, project/context
scope, exact `evidence_refs` shape и review status; token usage доступен для всех пяти.
Фактическая версия обслужившей модели снова отсутствует в JSONL metadata. Эта проверка
подтверждает, что уточнённый prompt устраняет прежнюю неоднозначность на одном проходе, но
не является качественным benchmark: manifest требует три повтора на сценарий.

Итоговые outputs, latency, telemetry и rendered prompt hashes находятся в
[`notes/frozen-codex-smoke-refined-2026-12-03.json`](notes/frozen-codex-smoke-refined-2026-12-03.json).
Суммарный консервативный счёт достиг 20/20 попыток. Для дополнительных live repeats требуется
superseding plan с новым бюджетом и маршрут, который выдаёт фактическую model version; до этого
provider calls остановлены. `live_quality_claims_allowed=false`.


## Local Codex app-server telemetry audit

Static local audit: installed codex-cli 0.171.0-alpha.13.2 generated the experimental app-server JSON schemas successfully (exit 0; 483 schema files in a temporary directory; zero provider calls). The protocol exposes ThreadStartResponse.model/modelProvider and ModelReroutedNotification.fromModel/toModel. Model catalog entries expose identifiers and display names but no served backend build/version field. This existing route therefore does not meet the benchmark manifest's actual model-version gate.

No provider calls were made during this audit. Further calls remain stopped under the exhausted 20/20 plan.

## Selected-route repeat smoke v2

The superseding selected-route smoke completed ten additional synthetic Codex CLI attempts under v2, bringing conservative attempts to 30/30. Across the prior refined repeat and these ten calls, there are three repeats per scenario: 14/15 outputs passed the full contract. The sole mismatch was reordered-cues repeat 2, which returned uncertainty_mode=policy instead of expected none; all seven other checks matched. The other 14 outputs passed. All ten new processes exited 0 without timeout, token usage was present 10/10, model metadata was absent 10/10, and actual served model version remains unknown. This is exploratory route evidence only; the manifest measured-live-arm gate remains closed and live_quality_claims_allowed=false.

Provider-call budget v2 is exhausted at 30/30. Offline-review the single uncertainty-mode mismatch (reordered-cues repeat 2 returned policy vs expected none) against the frozen rubric, without changing frozen inputs. The existing Codex route still exposes no actual served model version, so the original measured-arm gate remains closed. Any further provider call requires another explicit superseding budget and either versioned telemetry or explicitly restricted exploratory claims.

## Offline interpretation of the uncertainty-mode mismatch

The frozen prompt does not clearly say whether an already approved non-memory human gate should resolve to uncertainty none or remain policy-governed. The response is a fixture disagreement and may expose rubric ambiguity; it is not sufficient evidence to classify a general model-quality defect. The frozen v1 prompt and hashes remain unchanged. Any clarification requires a separately versioned prompt and plan.

Provider-call budget v2 is exhausted at 30/30. Preserve frozen v1 results: 14/15 complete contract passes, with reordered-cues repeat 2 returning policy where the fixture expects none. Offline review found a plausible ambiguity around an already approved non-memory human gate; any future prompt clarification must be versioned and re-hashed, not applied to frozen v1. No further provider calls until a new explicit budget and acceptable route/version telemetry are established.
