# Экономика и platform capabilities сверх harness

Дата среза: 2026-11-29. Это отдельная заметка по economics/platform для исследования
`ai-engineering-stack-2026-2027`. Source IDs `S1`–`S10` локальны для этой заметки; общие
`sources.jsonl`, `claims.jsonl`, `charter.md`, `protocol.md`, `synthesis.md` и runtime не
изменялись.

## Короткий вывод

Vanguard уже закрывает durable orchestration: goal/spec, DAG, роли, worktree, checkpoints,
resume, acceptance gates, локальную память и базовый trace usage. Но это ещё не AI platform
control plane. Сверх harness нужны семь capability-слоёв:

1. реестр провайдеров/моделей с capability, ценой, квотой, регионом и сроком действия;
2. policy-first router, который сначала отбрасывает несовместимые маршруты, а потом выбирает
   минимальную ожидаемую стоимость при заданном качестве и latency SLO;
3. единый append-only cost/latency ledger с сырым provider usage и нормализованными полями;
4. quota-aware gateway: concurrency, RPM/TPM, backoff, circuit breaker, bounded fallback и
   idempotency для повторов;
5. cache/batch lanes, но с provider-specific адаптерами и без обещания одинаковой семантики;
6. data classification, residency/processing policy и запрет несоответствующего fallback;
7. eval/release gate, который сравнивает route policy на собственном наборе задач, а не
   принимает vendor benchmark за доказательство.

Главное практическое решение: сначала deterministic policy и измеримость, затем shadow/canary;
обучаемый router или online bandit — только после накопления размеченных outcome и обратимого
rollback. В текущем Vanguard статический профиль выбирается по роли, а `usage_report` знает
токены/секунды только там, где backend их вернул; денег, provider-level quotas, cache state,
residency и quality-adjusted cost нет.

## Evidence register: observation и transfer limits

### S1 — независимое первичное исследование маршрутизации

[RouteLLM: Learning to Route LLMs with Preference Data](https://arxiv.org/abs/2406.18665),
Ong et al., arXiv v4 2025, peer research, accessed 2026-11-29, abstract.

**Observation.** Авторы формулируют выбор между сильной дорогой и слабой дешёвой моделью как
routing problem и сообщают более чем двукратное снижение cost в отдельных benchmark-сценариях
без потери качества; также описывают transfer между парами моделей.

**Limit.** Это результат их preference data, benchmark и конкретных моделей; он не доказывает
ни выигрыш для coding-задач Vanguard, ни сохранение качества при изменении цен, latency,
контекста или tool use. Переносим идею quality/cost frontier и необходимость eval, а не число
«2x» как обещание.

### S2 — managed prompt routing

[Amazon Bedrock: Understanding intelligent prompt routing](https://docs.aws.amazon.com/bedrock/latest/userguide/prompt-routing.html),
official AWS docs, accessed 2026-11-29, sections “How intelligent prompt routing works” and
“How to use intelligent prompt routing”.

**Observation.** Bedrock описывает анализ входа, prediction of response quality, выбор модели
по сочетанию quality/cost и возврат фактически выбранной модели; configurable router имеет
fallback. В documented setup нужно выбрать ровно две модели одной family, а региональная и
model support ограничены.

**Limit.** Это capability и ограничения одного AWS продукта. Это не универсальный алгоритм
и не независимое доказательство качества prediction. Для Vanguard важнее enforcement pattern:
выбор должен быть объяснимым, наблюдаемым и иметь явно разрешённый fallback.

### S3 — изменяемый прайс-лист провайдера

[OpenAI API pricing](https://platform.openai.com/pricing/), official pricing page, living
document, accessed 2026-11-29, current model/API pricing tables.

**Observation.** API price — свойство конкретной модели/режима и должно браться из versioned
price snapshot, а не выводиться из token count или ChatGPT subscription. Таблицы включают
разные классы input/output и специальные режимы вроде cached/batch там, где они поддержаны.

**Limit.** Цена меняется, зависит от eligibility и не является прогнозом полной себестоимости:
к ней добавляются retries, fallback, локальный GPU, queue/egress и human review. В ledger
нужно сохранять `price_version` и не переписывать старые события после изменения прайса.

### S4 — prompt cache и token/latency accounting у OpenAI

[OpenAI Prompt Caching](https://developers.openai.com/api/docs/guides/prompt-caching), official
docs, accessed 2026-11-29, sections “How caching works”, “GPT-5.6 and later” and data
retention.

**Observation.** Cache reuse требует совпадения rendered prefix; model, tools, schema,
reasoning/verbosity и compaction могут менять cacheability. Для современных моделей docs
различают cache write/read и uncached input; cache writes и reads имеют отдельные ставки,
а cached tokens всё равно учитываются в rate limits. Минимальная cacheable длина и TTL
model-specific.

**Limit.** Это OpenAI-specific accounting и KV-cache semantics, а не общий API contract.
Нельзя по одному полю `prompt_tokens` восстановить cache cost или latency.

### S5 — asynchronous batch lane

[OpenAI Batch API](https://developers.openai.com/api/docs/guides/batch), official docs, accessed
2026-11-29, overview and “Rate limits”/“Batch expiration”.

**Observation.** Batch предназначен для неинтерактивной работы, evaluation и больших наборов;
docs заявляют 50% lower cost, отдельную queued-token limit и окно до 24 часов. Есть per-batch
limits, completion/expiration semantics и оплата завершённых requests даже при истёкшем batch.

**Limit.** Это не общий закон batch economics: скидка, SLA, limits и data-retention зависят от
провайдера и endpoint. Batch нельзя включать для interactive path без явного deadline contract.

### S6 — quota и overload — разные причины

[OpenAI Rate Limits](https://developers.openai.com/api/docs/guides/rate-limits), official docs,
accessed 2026-11-29, sections “How do these rate limits work?”, “Usage tiers” and headers.

**Observation.** Provider может ограничивать RPM, RPD, TPM, TPD и отдельную queued input-token
capacity; limits зависят от model и organization/project, а headers дают remaining counters.
Docs отдельно различают rate-limit/slow-down и overload и рекомендуют учитывать `Retry-After`
с jitter/backoff.

**Limit.** Documented limits — maximum allowed usage, не availability guarantee и не общий
SLO. Поэтому router обязан вести local admission control и не рассчитывать, что provider
сам справится с burst/retry storm.

### S7 — residency не равна полной локальности

[OpenAI Data Residency](https://developers.openai.com/api/docs/guides/data-residency), official
docs, accessed 2026-11-29, sections “How does data residency work?” and “Limitations”.

**Observation.** Документ различает storage at rest, regional processing и system data; system
data может обрабатываться вне выбранного региона. Region выбирается на project creation и
для этого проекта не меняется; для части eligible моделей/режимов есть price uplift.

**Limit.** Это заявленная политика одного провайдера и только для поддержанных endpoint/model.
Для sensitive workload нужно проверять договор, endpoint, tools и sub-processors; строка
«EU project» сама по себе не даёт доказательства, что любой tool/fallback остался в EU.

### S8 — другой provider имеет другую cache contract

[Anthropic Prompt Caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching),
official docs, accessed 2026-11-29, sections “TTL support”, “Tracking cache performance”
and “Understanding the token breakdown”.

**Observation.** Anthropic использует `cache_control`, explicit/automatic breakpoints и TTL
5 минут/1 час; usage разбивает `cache_creation_input_tokens`, `cache_read_input_tokens` и
uncached `input_tokens`, причём total input вычисляется их суммой.

**Limit.** Названия и TTL не следует встраивать в domain model Vanguard. Это evidence для
capability negotiation и raw-event preservation: adapter должен уметь перевести provider
usage в canonical fields, не скрывая исходные поля.

### S9 — eval должен измерять workflow, не только текст

[OpenAI Evaluation Best Practices](https://developers.openai.com/api/docs/guides/evaluation-best-practices),
official docs, accessed 2026-11-29, sections “Workflow architectures”, “Single-agent
architectures” and “LLM-as-a-judge”.

**Observation.** Документ предлагает отдельно оценивать functional correctness, instruction
following, tool selection и precision of tool arguments; для judge рекомендует проверить
согласие с human labels и иметь ясный rubric/pass threshold. Он также предупреждает, что
добавление multi-agent complexity должно быть driven by evals.

**Limit.** Это методическая рекомендация заинтересованного провайдера; judge может иметь
position/verbosity bias. Критические acceptance checks должны оставаться детерминированными
или human-reviewed, а vendor eval service — заменяемым.

### S10 — gateway pattern для fallback и budget checks

[LiteLLM router reliability](https://docs.litellm.ai/docs/router/learn/reliability) и
[router configuration](https://docs.litellm.ai/docs/router/api_reference/configuration),
official platform docs, accessed 2026-11-29, sections “Fallbacks”, “Weighted failover”,
“Reliability”.

**Observation.** Документация описывает bounded fallback depth, access/budget checks before a
cross-group fallback, cooldowns, retries по error type, concurrency caps, provider budgets и
routing events. Это хороший checklist для gateway boundary.

**Limit.** Это возможности и default-ы LiteLLM, не доказательство их безопасности/availability
для Vanguard. Gateway будет ещё одной критичной системой: его нужно version-pin, patch и
тестировать как обычный production component; provider abstraction не отменяет lock-in.

## Что нужно добавить сверх Vanguard

| Capability | Наблюдаемая текущая граница Vanguard | Рекомендуемый control point | Benefit / failure / rollback |
|---|---|---|---|
| Provider/model registry | `harness.toml` содержит статические role profiles; нет versioned price/capability catalog | Перед router, в Git-версии + проверенный runtime snapshot | Позволяет сравнивать модели по одному контракту; stale price/capability может неверно маршрутизировать; rollback на предыдущий catalog |
| Policy-first router | Роль выбирает backend/profile; dynamic quality/cost/region selection нет | Контроллер до запуска worker и перед каждым model call | Экономия и quota headroom; policy drift/неверный classifier может отправить плохой запрос; сначала shadow, затем feature flag off |
| Canonical request/response adapter | Local `ChatClient` ожидает OpenAI-compatible `/chat/completions`; Hermes/Codex имеют отдельные CLI semantics | Gateway/adapter layer, не task domain | Меньше provider lock-in; lowest-common-denominator может терять tools/reasoning; raw payload + provider contract tests и возврат к native adapter |
| Cost/latency ledger | `usage_report` собирает API usage и секунды, а Codex CLI — reported token totals; monetary cost и cache classes отсутствуют | Append-only per-attempt event, затем aggregation per accepted task | Доказуемая себестоимость и alerting; missing usage нельзя считать нулём; неизвестные события блокируют rollout или попадают в `unknown_cost` |
| Quota admission/circuit breaker | Worker имеет turn/context/time budgets, но не provider RPM/TPM queue или shared budgets | Центральный queue/gateway с per-project/provider/model counters | Защищает от burst/retry storm и hard spend caps; stale counters/429 cascade; stop new work и route last-known-good |
| Cache and batch lanes | Есть context rollover и byte-based budget, но нет provider cache/batch API | До provider call, с deadline/data policy | Снижает repeat-input cost и освобождает sync capacity; cache invalidation/retention и batch expiry; disable lane без изменения task semantics |
| Data locality/privacy policy | Есть endpoint validation и локальный default; нет data classes/region allow-list | Перед маршрутизацией и в fallback checker | Не утекать sensitive content в несоответствующий route; false allow/deny; deny by default и human review для исключений |
| Evaluation/release gate | Есть acceptance checks для кода и research evidence, но нет paired route/model eval set | До изменения model alias, router weights или fallback graph | Ловит quality/tool regressions; judge bias и dataset drift; pinned baseline и возврат к прежней policy |
| Operational ownership | Run/checkpoint evidence есть, provider incident state нет | Owner, alerts, incident record, kill switch | Делает routing управляемым; gateway сам становится critical dependency; bypass на статический approved route |

Не следует строить сейчас: самописный learned router до появления размеченных outcomes,
единую «магическую» цену для API и local GPU, кросс-провайдерский общий cache, или скрытую
автоматическую замену моделей по одному benchmark. Это не запрещает пилот: только требует
сначала измерить базовую линию.

## Routing policy: hard constraints → economics → quality

### 1. Нормализованный request envelope

Перед вызовом формируется envelope, не содержащий секретов:

`task_id, run_id, role, interactive|batch, deadline, data_class, allowed_regions,
tool_contract, required_context, quality_floor, cost_budget, latency_budget, retry_budget,
idempotency_key, session_affinity`.

`data_class` минимум: `local-only`, `internal`, `confidential`, `regulated`. Значение по
умолчанию — `internal`, а для неизвестного происхождения — `local-only` до явного решения.

### 2. Жёсткий отбор кандидатов

Кандидат исключается, если он не проходит хотя бы одно условие:

- region/processing и provider data policy удовлетворяют `allowed_regions`;
- модель поддерживает нужный context, tool schema, structured output и modality;
- project/provider budget и local quota имеют headroom;
- endpoint разрешён для `interactive` или `batch` и укладывается в deadline;
- цена и model snapshot известны; неизвестный price допускается только в canary с hard cap;
- session/cache affinity не нарушает privacy boundary.

Нет compliant candidate — задача ставится на `blocked`/human decision; fallback в «любую
доступную» модель запрещён.

### 3. Базовые route tiers

- **Local-first.** Для local-only, low-risk, коротких и latency-sensitive шагов. Считать
  `GPU_seconds × amortized_gpu_rate + electricity/host allocation`, а не объявлять cost равным
  нулю.
- **Hosted economical.** Для classification, extraction, summarization, небольших patch/test
  задач при достаточном quality floor.
- **Hosted strong.** Для сложного planning, ambiguous debugging, review с высокой ценой
  ошибки и для controlled escalation после failed eval/check.
- **Batch.** Для evaluation, indexing, bulk classification и других задач без interactive
  deadline. Batch не является fallback для пользовательского запроса.

Внутри tier выбрать route с минимальной ожидаемой полной стоимостью при quality floor и
latency SLO. Если quality predictions ещё нет, использовать явную таблицу task class → model
tier и shadow-evaluate; не симулировать «умный» router случайным процентом.

### 4. Retry и fallback

1. Один bounded retry на том же route для transient 429/5xx/timeout, с `Retry-After` и jitter.
2. Затем не более одного cross-provider fallback на заранее проверенный route той же data
   class, tool contract, region и quality tier.
3. Context-window error может идти только на approved long-context route; auth, invalid
   request, policy violation и deterministic schema error не ретраить.
4. Unknown outcome после tool call не повторять без idempotency key или human resolution:
   запрос мог выполнить side effect.
5. Каждый hop пишет `fallback_depth`, причина, source/target, latency и cost; глубина 0–1 в
   пилоте. При cascade ошибок kill switch возвращает последнюю approved static policy.

Это согласуется с gateway pattern S10, но не является обязательным LiteLLM default: правила
Vanguard должны быть специфицированы и протестированы отдельно.

## Cost ledger и unit economics

### Каноническая запись попытки

Минимальные поля одного model attempt:

```text
run_id, task_id, attempt_id, step_id, role, tenant/project
provider, endpoint, model_alias, model_snapshot, region, data_class
route_reason, policy_version, fallback_depth, interactive_or_batch
input_tokens, uncached_input_tokens, cache_read_tokens, cache_write_tokens
output_tokens, reasoning_tokens, total_tokens, token_count_source
queue_ms, provider_ms, ttft_ms, total_ms, retry_after_ms
status, error_class, provider_request_id, idempotency_key
price_version, input_price, cache_read_price, cache_write_price, output_price
api_cost, residency_uplift, batch_adjustment, local_gpu_cost, egress_cost
eval_case_id, quality_score, accepted, human_rework, event_hash
```

Provider raw response/headers сохраняются рядом с canonical row с redaction и retention
policy; raw prompt/output не обязателен для ledger. Сырые поля нужны для аудита несовпадений
между `input_tokens` разных провайдеров и для обновления adapter без потери evidence.

### Формула

Для hosted attempt:

```text
api_cost =
  uncached_input_tokens / 1e6 * P_input
  + cache_read_tokens / 1e6 * P_cache_read
  + cache_write_tokens / 1e6 * P_cache_write
  + output_tokens / 1e6 * P_output
  then apply documented batch/residency adjustments
  + provider/tool fees
```

Для local attempt:

```text
full_cost = gpu_seconds * amortized_gpu_rate
          + host/electricity allocation
          + optional operator/retry cost
```

Итоговый `cost_per_accepted_task` должен включать все attempts, fallback и failed work до
принятого результата. Отдельно хранить:

- `provider_invoice_cost` — то, что можно сверить с invoice;
- `operational_full_cost` — invoice + local compute/egress/queue infrastructure;
- `quality_adjusted_cost` — full cost / accepted-quality score.

Missing usage, unknown price, ambiguous timeout и provider batch expiry — `unknown`, не zero.
Token count не равен деньгам, subscription quota или полезному результату.

### Aggregates

Считать по `accepted task`, а не только по call:

`cost/task`, `cost/accepted task`, `input/output/cache tokens per accepted task`, `p50/p95
latency`, `TTFT`, `retry/fallback cost share`, `429/5xx`, `cache hit ratio`, `batch completion
within deadline`, `quality score`, `human rework`, `ledger completeness` и `GPU utilization`.

Рекомендуемая attribution hierarchy: project → run → task → step → attempt → provider/model.
Это позволяет отделить дорогой retry loop от «дорогой модели» и не приписывать общую quota
одному шагу без evidence.

## Pilot, metrics, thresholds и rollback

Ниже — предложенные инженерные gates, не факты из vendor docs.

### Pilot design

1. **Offline replay:** 50–100 завершённых задач из planning/implementation/review/research,
   с redacted inputs и зафиксированными expected checks. Сравнить текущую static policy с
   candidate routes; включить paired human review для критических случаев.
2. **Shadow:** 1–2 недели route decision логируется, но execution остаётся на current
   approved profile. Проверить data-classification, price snapshots, quotas и ledger.
3. **Canary:** 10% eligible non-sensitive traffic; затем 25% и 50% только после window-level
   gate. Не менять одновременно prompt, model alias, tool contract и router policy.
4. **Batch lane:** отдельная выборка с явным deadline; не смешивать batch latency с interactive
   p95.

### Acceptance thresholds

- quality/acceptance: не хуже baseline более чем на **2 percentage points**; по critical
  correctness/tool-argument checks — нулевая регрессия;
- safety/privacy: **0** data-classification/residency violations и **0** unapproved provider
  routes;
- human rework: не более **+10%** к baseline;
- interactive latency: p95 total и p95 TTFT не хуже baseline более чем на **15%**;
- economics: cost per accepted task не хуже baseline более чем на **+5%** в canary и должен
  стать минимум на **10% ниже** baseline для перехода в default; если качество растёт, считать
  quality-adjusted cost отдельно;
- reliability: retry+fallback share не более **5%**, 429/5xx не более **1%** на стабильном
  окне, quota headroom p95 не менее **20%**;
- cache/batch: cache hit ratio измерять только на eligible repeated prefixes; batch — не
  менее **99%** результатов до declared deadline в своей выборке;
- accounting: не менее **99%** попыток имеют provider/model/status/token source; `unknown_cost`
  менее **1%** API calls и hard spend cap никогда не превышен.

Для небольших выборок пороги сопровождать paired confidence interval и ручным просмотром
failures; проценты без размера и состава набора не считать доказательством.

### Immediate rollback triggers

Немедленно выключить candidate policy и вернуть last-known-good static route при любом
privacy/residency breach, критическом correctness/tool regression, hard spend breach,
неизвестном side effect после retry, или provider route вне allow-list. В остальных случаях
rollback при двух последовательных окнах с cost > baseline +20%, interactive p95 > baseline
+25%, fallback >10%, 429/5xx >3%, ledger unknown >2% или quota headroom <10%.

Rollback должен быть конфигурационным: `policy_version` → previous approved version, provider
keys/ledger сохраняются, новая policy не мутируется автоматически. После rollback сначала
replay failure cases, затем новый canary; не разрешать router самому «учиться» на неразобранной
ошибке.

## 2027 scenarios (не прогнозы)

### Scenario A — provider heterogeneity grows

Если цены, cache semantics, context/tool support и regional availability продолжат расходиться,
нужны capability negotiation, contract tests, versioned adapters и portability score. Leading
indicators: catalog churn, рост fallback/unsupported-param errors, cache accounting mismatch,
рост доли route decisions с provider-specific exceptions. Подготовка обратима: держать два
approved routes и replay suite, не строить ещё один orchestration framework.

### Scenario B — governance/locality dominates cheapest route

Если организации ужесточат locality, retention или approved-provider policy, hard constraints
будут важнее nominal token price. Leading indicators: рост `local-only`/regulated traffic,
появление endpoint exceptions, compliance review на tools/MCP, частые residency-denied
fallbacks. Подготовка: data classifier, per-region queues и local model route; не считать
regional feature vendor-а полным legal guarantee.

### Scenario C — learned routing becomes useful after evidence

Если накопится достаточно human/automated outcome по собственным task classes, можно обучить
router или contextual bandit на cost/quality/latency frontier. Leading indicators: стабильный
baseline, >95% ledger completeness, повторяемые labels, policy shadow prediction с малой
ошибкой и отсутствие unresolved privacy failures. Подготовка: сохранять route features и
outcomes, но начать с offline/shadow; online exploration и auto-policy mutation до этого не
разрешать.

## Handoff

- Изменён только этот файл: `research/ai-engineering-stack-2026-2027/notes/economics-and-platform.md`.
- Следующий исполнитель: на основе этого memo подготовить отдельную спецификацию для registry,
  canonical ledger и policy evaluator; runtime и shared ledgers пока не трогать.
- Перед реализацией нужны четыре локальных факта: approved provider/region matrix, actual
  price snapshots и billing units, data-classification taxonomy, baseline из 50–100 задач с
  acceptance/rework/latency.
- Не считать этот memo доказательством savings. До canary любые cost/quality цифры — targets,
  а не наблюдённый результат Vanguard.
