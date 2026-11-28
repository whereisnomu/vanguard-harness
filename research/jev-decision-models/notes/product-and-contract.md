# Jev / TypeSafe: product and typed-decision contract

Исследование выполнено 2026-11-28. Ниже приведены только первичные/официальные материалы TypeSafe и Jev. Формулировки разделены на документированные факты, vendor claims и неизвестное. Локаторы — заголовки и номера строк, возвращённые официальными страницами/API на дату исследования; для JSON указан номер строки в опубликованном OpenAPI-документе.

## Короткий вывод для Vanguard

Документированная модель Jev — это удалённый `System One` API: приложение передаёт состояние и именованные вопросы, а получает типизированные ответы, вероятности и иногда `confidence`. TypeSafe прямо описывает Jev как узел быстрых суждений, а не как слой, который должен принимать всё бизнес-решение: код должен разложить задачу на атомарные вопросы, применить детерминированную логику и сам решить, действовать ли, запросить ли проверку или передать человеку.

Это делает Jev потенциально подходящим для низкорисковых классификаций/маршрутизации внутри Vanguard, но не доказывает пригодность для автономной интеграции. Для проекта следует считать `abstain` внешним состоянием policy-layer: в публичном API нет отдельного типа `abstain`, `unknown` или `no_match`. Его нужно реализовывать порогами, companion-вопросом `Noul`, проверкой схемы и явной веткой `review/unavailable`.

## 1. Официальный API и версия контракта

### Документировано

- Публичная API-схема — OpenAPI 3.1, API info version `0.2.0`, сервер `https://api.typesafe.ai`; аутентификация — `Authorization: Bearer <API_KEY>`. Официальная схема описывает `GET /v1/models` и `POST /v1/systemone`. [OpenAPI JSON](https://api.typesafe.ai/openapi.json), строка 0 (`info`, `openapi`, `servers`); строки 1-3 (операции и security).
- `GET /v1/models` возвращает доступные модели/алиасы с `name`, `description` и `release_date`; имя из ответа используется в поле `model` запроса. [OpenAPI JSON](https://api.typesafe.ai/openapi.json), строки 1 и 17-18; [Models — Listing models](https://docs.typesafe.ai/models#listing-models), раздел `Listing models`, строки 87-89 и 96-114.
- `POST /v1/systemone` принимает `model`, `state` и непустой объект `questions`; ответ содержит `model`, `answers` и `usage`. Имена в `questions` становятся ключами в `answers`; тип ответа должен соответствовать типу вопроса. [OpenAPI JSON](https://api.typesafe.ai/openapi.json), строки 23-30; [Primitives — What comes back](https://docs.typesafe.ai/primitives#what-comes-back), строки 63-75.
- `state` может быть строкой, JSON-объектом или массивом. Все вопросы одного запроса видят одно состояние и оцениваются независимо; несколько типов можно смешивать. Аудио и видео нативно не поддерживаются. [State](https://docs.typesafe.ai/concepts/state), строки 21-39.
- Официальные SDK дают typed questions/answers для Python и JavaScript/TypeScript; HTTP API можно вызывать из любого языка. SDK по умолчанию выполняют retries. [Client SDKs](https://docs.typesafe.ai/sdk), строки 19-34.
- Успешный ответ включает `usage.input_tokens` и `usage.output_tokens`; OpenAPI описывает ошибки `400` для application validation и `422` для request validation. [OpenAPI JSON](https://api.typesafe.ai/openapi.json), строки 1-7, 17 и 29-32.

### Типы вопросов и ответов

| Тип | Вход | Ответ | Ограничения/смысл |
|---|---|---|---|
| `noul` | Да/нет, optional `criteria.true/false` | `noul` от 0 до 1 | Вероятность `yes/true`; отдельного `confidence` нет. Значение около 0.5 означает неуверенность. [Noul](https://docs.typesafe.ai/primitives/noul), строки 19-30 и 82-103; [OpenAPI JSON](https://api.typesafe.ai/openapi.json), строки 18-19. |
| `choice` | Map вариантов `name -> description` | `choice`, `probabilities`, `confidence` | Выбирается один вариант из заданных; в OpenAPI `criteria` — от 1 до 255 вариантов. [Choice](https://docs.typesafe.ai/primitives/choice), строки 19-24 и 36-42; [OpenAPI JSON](https://api.typesafe.ai/openapi.json), строки 13-16. |
| `score` | Ordered list уровней | `score`, `legend`, `probabilities`, `confidence` | `score` — probability-weighted average и может быть дробным; API принимает 1-10 уровней. [Score](https://docs.typesafe.ai/primitives/score), строки 19-35 и 86-93; [OpenAPI JSON](https://api.typesafe.ai/openapi.json), строки 19-23. |
| `box` | Инструкция поиска объекта в изображении | `box` с `top/bottom/left/right` и `confidence` | Preview/danger-zone тип только для Jev 1.14; координаты нормированы 0..1. [Box](https://docs.typesafe.ai/primitives/box), строки 19-26 и 51-74; [Jev 1.14 announcement](https://typesafe.ai/blog/jev-1-14), разделы `Types Beyond Decisions` и `Composable Images`, строки 44-60. |

Типы ответа образуют discriminated union по полю `type`: `noul`, `choice`, `score`, `box`. Это schema/type guarantee на форму ответа, но не гарантия семантической правильности суждения. [OpenAPI JSON](https://api.typesafe.ai/openapi.json), строки 7-18 и 27-30; [System One](https://docs.typesafe.ai/concepts/system-one), раздел `How it differs from an LLM`, строки 24-34.

## 2. Probability, confidence и abstain

### Документировано

- Для `Choice` `probabilities` содержит распределение по всем заданным вариантам, а `confidence` — сводную величину от 0 до 1. Для `Score` распределение идёт по уровням, а `score` вычисляется как взвешенное среднее уровней. [Primitives](https://docs.typesafe.ai/primitives#what-comes-back), строки 65-75; [Score — Response structure](https://docs.typesafe.ai/primitives/score#response-structure), строки 86-92.
- TypeSafe определяет `confidence` как функцию уже возвращённого распределения, а не как независимый второй прогноз. Для `Choice` документирована формула через максимальную вероятность и число вариантов; для `Score` — формула через probability-weighted distance от наиболее вероятного уровня. [Confidence — How confidence is calculated](https://docs.typesafe.ai/confidence#how-confidence-is-calculated), строки 107-144.
- Для `Noul` вероятность сама является сигналом неопределённости; TypeSafe приводит стартовые пороги 0.7 для `yes` и 0.3 для `no`, а интервал между ними предлагает отдавать отдельной ветке. [Confidence](https://docs.typesafe.ai/confidence), строки 74-86; [Noul — Reading a Noul](https://docs.typesafe.ai/primitives/noul#reading-a-noul), строки 82-103.
- TypeSafe рекомендует выбирать пороги по риску действия, а не использовать одно глобальное значение: низкая вероятность — не действовать, попросить уточнение, отдать человеку или использовать другой system. В примере для высокорискового approve-transfer используется более строгий порог `p > 0.93`. Это рекомендация документации, не универсальная валидация порога для Vanguard. [Confidence — Three paths for acting on an answer / Thresholds scale with risk](https://docs.typesafe.ai/confidence#three-paths-for-acting-on-an-answer), строки 29-73.
- Для `Choice` документация советует companion `Noul`, который проверяет, подходит ли вообще какой-либо вариант; это предпочтительнее, чем полагаться на `other/none of the above`, потому что такой вариант конкурирует с реальными вариантами. [Primitives — Choose a question type](https://docs.typesafe.ai/primitives#choose-a-question-type), строки 53-62; [Choice — Good practice](https://docs.typesafe.ai/primitives/choice#good-practice-ask-more-than-one-question-per-request), строки 92-96.
- Для `Box` ответа “не найдено” нет: тип всегда возвращает bounding box. Официальная рекомендация — параллельно задать `Noul` о наличии объекта и игнорировать `Box`, если `Noul` низок. [Box — Writing Box questions](https://docs.typesafe.ai/primitives/box#writing-box-questions), строки 112-124.

### Не документировано / следствие для контракта

- В текущем публичном OpenAPI и основных официальных страницах не найден отдельный ответ/поле/enum `abstain`, `unknown`, `no_match` или `unavailable`: `Answer` ограничен четырьмя типами выше. Поиск `abstain` в [OpenAPI JSON](https://api.typesafe.ai/openapi.json), [Primitives](https://docs.typesafe.ai/primitives) и [Confidence](https://docs.typesafe.ai/confidence) совпадений не дал. Это отсутствие в опубликованном контракте, а не доказательство, что внутренние модели никогда не воздерживаются.
- Поэтому для Vanguard `abstain` должен быть явной оболочкой над ответом Jev: например, `review_required` при низком `noul`/выбранной вероятности/`confidence`, `unsupported_input` при непокрытом пространстве вариантов и `provider_error` при 4xx/5xx/timeout. Это архитектурный вывод, не функция, обещанная API.

## 3. Модель и эксплуатационные ограничения

### Версия и стабильность

- На странице моделей текущими указаны `jev-1.14.0` и `jev-1.13.0`; Jev 1.14 объявлен новым релизом от 2026-10-14. Для 1.14 доступны `Choice`, `Score`, `Noul`, `Box`; для 1.13 — первые три. [Models — Current models](https://docs.typesafe.ai/models#current-models), строки 23-38; [Jev 1.14 announcement](https://typesafe.ai/blog/jev-1-14), дата 2026-10-14 и раздел `jev-1.14.0`, строки 74-79.
- `jev-latest` — mutable alias, сейчас указывает на `jev-1.14.0`; `jev-preview` сейчас указывает туда же, но может уйти вперёд. Ответ содержит фактический versioned model ID. TypeSafe прямо советует pin-ить versioned ID, если пороги confidence настроены под конкретную версию. [Models — Aliases](https://docs.typesafe.ai/models#aliases), строки 67-77.

### Context, batching и danger zone

- Для Jev 1.14/1.13 документированы default limits: 64k tokens на request и 32k на одну question; отдельного лимита числа вопросов нет, пока запрос помещается в оба контекстных лимита. [Models — Current models / Context length](https://docs.typesafe.ai/models#context-length), строки 26-46.
- Есть небольшая расхождённость внутри публичного контракта: narrative-документация Score рекомендует как минимум два уровня, тогда как OpenAPI schema допускает `criteria.minItems: 1` при `maxItems: 10`. Для Vanguard следует валидировать минимум два уровня на своей стороне. [Score — Request structure](https://docs.typesafe.ai/primitives/score#request-structure), строки 26-35; [OpenAPI JSON](https://api.typesafe.ai/openapi.json), строки 22-23.
- `TypeSafe-Danger-Zone-Long-Context: true` поднимает оба лимита до 262k tokens, но официальная документация прямо предупреждает, что long-context медленнее и менее точен, чем default limits. [Models — Long context](https://docs.typesafe.ai/models#long-context), строки 45-63.
- Вопросы одного запроса оцениваются параллельно; TypeSafe рекомендует speculative fan-out и сообщает в документации cookbook, что в одном примере 13 вопросов были 12.2x дешевле и 11.8x быстрее отдельных запросов. Это vendor example, не гарантия для Vanguard. [Primitives — Ask speculative questions](https://docs.typesafe.ai/primitives#ask-speculative-questions), строки 156-165.
- Картинки и `Box` требуют `TypeSafe-Danger-Zone-Images: true` и официально помечены как `Dreamer-ready`: формат, лимиты и accuracy могут меняться между релизами, production readiness не заявлена. [Images](https://docs.typesafe.ai/images), строки 19-31; [Box](https://docs.typesafe.ai/primitives/box), строки 19-25.

## 4. Latency и cost

### Факты тарифа / лимитов

- Help Center указывает цену `$0.042` за миллион input tokens; output tokens бесплатны. Указаны prepaid credits, optional auto-recharge, invoice billing; при исчерпании баланса запросы возвращают HTTP 402. [How much does Jev cost?](https://help.typesafe.ai/articles/5187202169-how-much-does-jev-cost), дата обновления 2026-11-03, строки 8-27.
- Та же статья указывает стартовые лимиты организации 100k tokens/sec и 80 requests/sec; более высокие лимиты доступны отдельно. Reference docs подтверждают, что превышение token/request limit даёт `429`, а SDK умеют ждать `retry-after`. [How much does Jev cost?](https://help.typesafe.ai/articles/5187202169-how-much-does-jev-cost), строки 24-30; [Models — Rate limits](https://docs.typesafe.ai/models#rate-limits), строки 64-66.

### Vendor claims, не независимое доказательство

- В официальном launch announcement заявлены 70-500 ms end-to-end для TypeSafe и потенциальное преимущество 40x-200x на System One-shaped queries. Сам же источник уточняет, что опубликованные speed evals обычно запускались с ноутбуков на West Coast. [Introducing System One Models & Jev](https://typesafe.ai/blog/introducing-system-one-models-and-jev), дата 2026-09-15, раздел `Frontiers, Old and New`, строки 47-67 и `Evidence / Technical Results`, строки 69-79.
- Home page/launch material заявляет 193.6x faster и 444.6x cheaper. TypeSafe объясняет, что эти числа получены на четырёх workflow evals, ожидает их ближе к верхней границе real-world gains и признаёт возможный bias: workflow создала команда model capabilities, reference — среднее GPT-6 Astra и Fable 5.1, а LLM-сравнение использует TypeSafe wrapper. [Introducing System One Models & Jev](https://typesafe.ai/blog/introducing-system-one-models-and-jev), раздел `Workflow evals` и `Nuance`, строки 96-116; [Workflow evals](https://evals.typesafe.ai/), разделы `Structured workflows for automation tasks`, `How we evaluate` и `Decompose the work, build a harness`, строки 3-24.
- Поэтому для Vanguard эти latency/cost/quality ratios следует считать hypothesis для локального pilot, а не SLA или переносимым benchmark result. Публичная страница не предоставляет независимого p50/p95/p99, регионального разреза, confidence calibration table для Jev или внешней репликации в workload Vanguard.

## 5. Privacy и deployment

### Документировано

- Help Center сообщает: Jev не обучается на customer inputs/outputs; заказчик владеет inputs/outputs. Для эксплуатации TypeSafe всё же обрабатывает данные, а telemetry включает technical logs, hashes, summary statistics, classifications и usage metrics; по утверждению страницы telemetry не содержит содержимое inputs/outputs. [How is submitted data used or retained?](https://help.typesafe.ai/articles/5974925716), дата обновления 2026-11-03, строки 8-22.
- Для обычного использования фиксированный retention period публично не указан; данные хранятся столько, сколько разумно необходимо для сервиса, удаление доступно по запросу. Страница Help Center говорит, что zero data retention удаляет request content сразу после ответа и доступен бесплатно каждой организации. [How is submitted data used or retained?](https://help.typesafe.ai/articles/5974925716), строки 23-31.
- Та же страница указывает, что обработка сейчас происходит в США. Trust Center дополнительно перечисляет AWS (USA, хранение/обработка live requests), Modal (USA, prompts обрабатываются, но не хранятся на compute nodes) и Cloudflare (worldwide monitoring). [How is submitted data used or retained?](https://help.typesafe.ai/articles/5974925716), строки 23-31; [Trust Center — Subprocessors](https://trust.typesafe.ai/), дата доступа 2026-11-28, строки 82-106.
- Enterprise page заявляет SOC 2 Type II, zero data retention для enterprise customers и отсутствие training/fine-tuning на prompts/inputs. [Enterprise](https://typesafe.ai/enterprise), раздел `Your Data`, строки 44-74 и FAQ, строки 88-104.

### Конфликт/неизвестное

- Есть официальная несогласованность по ZDR: Help Center говорит “free for every organization”, а Enterprise page — “available for enterprise customers”. Для проектного решения это нужно проверять по актуальному договору/поддержке, не трактовать рекламную страницу как юридическое обязательство.
- Публичные официальные страницы не дают подтверждённой инструкции для self-hosted, own-VPC или on-prem deployment. Enterprise FAQ только задаёт вопрос `Can we run Jev in our own VPC or on-premises?`, но публичного ответа рядом нет. [Enterprise](https://typesafe.ai/enterprise), строки 88-104. Следовательно, из доступных источников следует планировать Jev как hosted API в США, пока TypeSafe письменно не подтвердит другой deployment.
- Публичный Trust Center показывает security/compliance controls и SOC 2 resource, но это не заменяет review DPA, retention, subprocessor и региональных обязательств перед передачей проектных данных.

## 6. Ограничения и корректная интерпретация claims

- TypeSafe различает “calibrated decisions” и correctness: документация System One говорит, что calibration измеряется по группам предсказаний и не гарантирует правильность отдельного ответа. [System One — How it differs from an LLM](https://docs.typesafe.ai/concepts/system-one#how-it-differs-from-an-llm), строки 24-34.
- “Type-safe/no type errors” означает, что возможные значения и форма ответа ограничены схемой; это не означает, что выбранное значение семантически верно. В launch material TypeSafe отдельно признаёт vendor framing: schema matching гарантирован, а число “0% hallucinations” в графике не является empirical semantic accuracy result. [Introducing System One Models & Jev](https://typesafe.ai/blog/introducing-system-one-models-and-jev), раздел `Evidence / Technical Results` и `Hallucination and Type-safety`, строки 69-79 и 117-125.
- Для широкого вопроса TypeSafe рекомендует decomposition: отдельные atomic judgments, затем deterministic code. Официальный текст предупреждает, что одна большая Choice с длинными caveats ведёт к prompt gymnastics и ломается на новых edge cases. [Don’t Call It a Decision Model](https://typesafe.ai/blog/dont-call-it-a-decision-model), дата 2026-11-03, раздел `It’s about where Jev fits in a system`, строки 37-58.
- Нельзя считать отсутствие `abstain` безопасностью по умолчанию: `Choice` всё равно выбирает один из заданных вариантов, `Box` всегда возвращает box, а низкая уверенность становится meaningful только если вызывающий код реализует порог/эскалацию. [Primitives](https://docs.typesafe.ai/primitives#choose-a-question-type), строки 53-75; [Box](https://docs.typesafe.ai/primitives/box#writing-box-questions), строки 112-124.
- Не найдено публичного официального model card с независимыми тестами по accuracy/calibration, adversarial robustness, drift, reproducibility или error taxonomy именно для Jev 1.14.0. Публичные evals — TypeSafe-controlled workflow comparisons; сам TypeSafe просит не принимать их полностью и проводить собственные evals. [Jev 1.14 announcement](https://typesafe.ai/blog/jev-1-14), раздел `Measuring Intelligence`, строки 80-92.

## 7. Практический контракт-кандидат для Vanguard (инференс, не обещание TypeSafe)

Если Jev будет проверяться в Vanguard, безопасная оболочка должна:

1. Отправлять только bounded `state` и маленькие atomic questions; всю детерминированную проверяемую логику держать в коде.
2. Пинить `jev-1.14.0`, логировать response `model`, request schema version, input hash/ID, token usage и latency; не использовать `jev-latest` для calibrated thresholds без re-evaluation.
3. Валидировать discriminated-union response, наличие всех ожидаемых answer IDs и корректность probability map до любой side effect.
4. Для `Noul` использовать три исхода `yes/no/review`, а не насильно округлять 0.3-0.7; для `Choice` проверять вероятность выбранного действия и coverage companion `Noul`; для `Score` учитывать и `score`, и distribution/confidence.
5. Ввести отдельные состояния `review_required`, `unsupported_input`, `provider_error`, `timeout`, `rate_limited` и `unavailable`; это policy-layer Vanguard, не Jev API.
6. Не отправлять чувствительные данные до подтверждения региона/retention/DPA. Для hosted US-only пути нужен локальный redaction или явное разрешение пользователя/проекта.
7. До выбора Jev как default decision layer провести pilot на сохранённом workload Vanguard с p50/p95/p99, cost/request, calibration/reliability curves, coverage, abstain rate, error severity, drift across pinned/latest и сравнить с deterministic baseline и обычным structured-output LLM.

Эти пункты — инженерная рекомендация на основании задокументированного контракта и его пробелов; они не являются официальной гарантией TypeSafe.

## Source index

1. [TypeSafe OpenAPI JSON](https://api.typesafe.ai/openapi.json) — current published schema, API info version 0.2.0; accessed 2026-11-28.
2. [TypeSafe docs: System One](https://docs.typesafe.ai/concepts/system-one) — current product semantics and calibration caveat; accessed 2026-11-28.
3. [TypeSafe docs: Primitives](https://docs.typesafe.ai/primitives) — current question/answer composition; accessed 2026-11-28.
4. [TypeSafe docs: Noul](https://docs.typesafe.ai/primitives/noul), [Choice](https://docs.typesafe.ai/primitives/choice), [Score](https://docs.typesafe.ai/primitives/score), [Box](https://docs.typesafe.ai/primitives/box) — type contracts and limits; accessed 2026-11-28.
5. [TypeSafe docs: Confidence](https://docs.typesafe.ai/confidence) — probability/confidence formulas and threshold patterns; accessed 2026-11-28.
6. [TypeSafe docs: Models](https://docs.typesafe.ai/models) — versions, aliases, context, rate limits, data handling; accessed 2026-11-28.
7. [TypeSafe docs: State](https://docs.typesafe.ai/concepts/state) and [Client SDKs](https://docs.typesafe.ai/sdk) — input shapes and SDK behavior; accessed 2026-11-28.
8. [Introducing System One Models & Jev](https://typesafe.ai/blog/introducing-system-one-models-and-jev), 2026-09-15 — launch, vendor performance claims and their caveats; accessed 2026-11-28.
9. [Jev: For the builders AND dreamers](https://typesafe.ai/blog/jev-1-14), 2026-10-14 — Jev 1.14, danger-zone features and release policy claims; accessed 2026-11-28.
10. [Workflow evals](https://evals.typesafe.ai/) — official vendor evaluation methodology and four workflows; accessed 2026-11-28.
11. [Don’t Call It a Decision Model](https://typesafe.ai/blog/dont-call-it-a-decision-model), 2026-11-03 — official architecture guidance: judgment nodes plus code; accessed 2026-11-28.
12. [How much does Jev cost?](https://help.typesafe.ai/articles/5187202169-how-much-does-jev-cost), updated 2026-11-03 — price and rate-limit claims; accessed 2026-11-28.
13. [How is submitted data used or retained?](https://help.typesafe.ai/articles/5974925716), updated 2026-11-03 — training, retention, telemetry and region claims; accessed 2026-11-28.
14. [TypeSafe Enterprise](https://typesafe.ai/enterprise) and [Trust Center](https://trust.typesafe.ai/) — enterprise/privacy/deployment information; accessed 2026-11-28.
