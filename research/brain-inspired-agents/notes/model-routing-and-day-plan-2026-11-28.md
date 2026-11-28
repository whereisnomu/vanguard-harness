# Дневной план: GPT Luna 5/6 и Vanguard

Дата: 2026-11-28. Формат работы: до 8 часов суммарно, с bounded-попытками и checkpoint после
каждой фазы. План не обещает непрерывный процесс после перезагрузки: следующий клиент продолжает
его по `state.json` и этой записке.

## Что установлено до старта

- В официальной документации Hermes OpenAI Codex описан отдельным маршрутом с `gpt-6.2-astra`,
  `gpt-6.2-sol` и offline fallback `gpt-6-sol` [S-037].
- В официальной таблице Hermes для AWS Bedrock присутствуют `openai.gpt-6-luna` и
  `openai.gpt-5.6-luna`; это Bedrock IDs, а не доказательство доступности через текущий
  `openai-codex` OAuth [S-038].
- В текущем локальном Hermes OAuth подтверждён, но gateway ранее не ответил за 60 секунд на
  `gpt-6.2-sol` и `gpt-6-sol`; попытка создать новый Hermes task сейчас получила
  `WinError 10061` (локальный gateway refused connection). Это `provider-unavailable`/`timeout`,
  не semantic failure.
- Read-only readiness check 2026-11-28: AWS CLI отсутствует, AWS/BEDROCK credential environment
  names отсутствуют. Поэтому Bedrock Luna arm не запускался и получает outcome
  `provider-unavailable` без попытки подставить секреты или обходить авторизацию.

## Timeboxed рабочий день

| Фаза | Бюджет | Выход | Стоп-условие |
|---|---:|---|---|
| 1. Model/provider discovery | 45 мин | таблица ID → provider → auth → evidence | нет идентификатора или credentials: зафиксировать unavailable |
| 2. Evidence и benchmark contract | 90 мин | frozen manifest, telemetry schema, outcome taxonomy | пропуск claim locator или смешение provider/model: остановка |
| 3. Bounded live smoke | 120 мин | максимум по одной реплике на Luna 5/6 и Codex fallback | 60-секундный timeout, 401/403 или gateway отказ без повторов |
| 4. Fixture validation | 120 мин | contract tests для retrieval/replay/uncertainty/recovery | чужой project ID, неизвестный uncertainty mode или bypass review |
| 5. Architecture proposal | 60 мин | reversible proposal без runtime rollout | нет измеренного выигрыша: оставить pilot-only |
| 6. Review и handoff | 45 мин | validate, diff review, checkpoint, следующий action | unresolved provenance или dirty evidence |

## Модельный план

1. Сначала проверить, объявлены ли AWS Bedrock credentials и регион в рабочем окружении, не
   раскрывая их значения. Если доступны, использовать ровно `openai.gpt-5.6-luna` и
   `openai.gpt-6-luna` через Bedrock; записывать provider/model/version и exit class.
2. Если Bedrock недоступен, не подменять Luna Codex-моделями. Отдельно зафиксировать Codex arm:
   `gpt-6.2-sol` и `gpt-6-sol`, уже наблюдавшиеся как timeout/unavailable.
3. Для доступной ветки прогнать одинаковые frozen tasks: короткое планирование, checkpoint
   resume, selective replay candidate, typed uncertainty, safe abstention и recovery after
   interrupted worker. Не сохранять скрытые chain-of-thought; сохранять только решения, evidence,
   метрики и краткие summaries.
4. Сравнивать latency, valid outcome, provider-unavailable, timeout, invalid, semantic-failure,
   evidence completeness и human-review cost отдельно. Не строить общий score поверх разных
   provider routes.

## Non-Bedrock варианты

- `openai-codex` OAuth уже настроен. Профили `hermes_luna_5_codex` и
  `hermes_luna_6_codex` добавлены как candidate-only и сработают только если текущий Codex
  account catalog реально выдаёт эти точные IDs. Они не имеют права молча откатываться на другую
  модель.
- `openai-api` возможен при отдельном `OPENAI_API_KEY` и наличии Luna IDs в прямом API-каталоге;
  ключ не добавляется в репозиторий и не настраивается автоматически.
- Nous Portal/OpenCode могут быть отдельными Hermes providers, но их catalog/access/quota для
  Luna в этом окружении не проверены; их нельзя считать готовым маршрутом.
- LM Studio/local Qwen остаётся fixture/контрольной веткой и не является Luna-маршрутом.

Bounded follow-up smoke 2026-11-28 через уже авторизованный `openai-codex` с таймаутом 45 секунд
дал `timeout` для `gpt-5.6-luna` и `gpt-6-luna`. Это подтверждает, что Bedrock не является
единственным потенциальным маршрутом конфигурационно, но текущая live availability обоих
non-Bedrock candidate arms не доказана. Результат не является semantic-failure и не оценивает
качество моделей.

## Конечное решение дня

- `deploy`: только детерминированные контракты, telemetry и reversible checks, прошедшие fixture
  validation.
- `pilot-only`: selective replay, typed uncertainty и модельные маршруты Luna до live benchmark
  и human review.
- `blocked/unavailable`: конкретный provider route с причиной и повторяемым evidence.

Следующее исполняемое действие: прогнать локальную fixture-проверку frozen manifest/telemetry
contract, а live Luna arm оставить закрытым до явной настройки разрешённого Bedrock provider.

