# Synthesis: AI-engineering stack beyond a harness

## Актуализация: 1 декабря 2026, текущий Vanguard

Новый кодовый аудит и мнение о приоритетах находятся в [аудите](notes/2026-12-01-harness-gap-audit.md), с независимыми заметками по runtime и UI/apps. Нижележащий срез от 29 ноября сохраняется как исторический: в частности, C-021 и старая gap table **не описывают отсутствие evaluation manifests/replay в сегодняшнем коде**. Эти возможности уже реализованы; связь критериев с артефактами пользовательского результата остаётся частичной. [C-022]

Главные ближайшие улучшения: capability preflight (default Hermes и Codex-only browser), независимая UI/app outcome-приёмка и evidence, read-only planning для dirty tree; затем app-state adapters с read-back/reopen/rollback, backend-aware handoffs и run deadlines. Есть routing, частичные budgets и controller verification; расширять их нужно по измеренному baseline. [C-023] [C-024] [C-025] [C-026] [C-028]

Потенциальный performance hotspot: повторение проверок всех ранее объединённых задач и полных fingerprints. Квадратичное число check executions при указанной форме DAG следует из кода, но реальная задержка не замерена. Предложен bounded paired pilot по времени до принятого результата и исправлениям человеком. Приоритеты — инженерные гипотезы; primary guidance не доказывает эффект на Vanguard. [C-027] [C-029]

Проверены актуальные официальные материалы о context engineering, MCP, visual/a11y testing, UI Automation и Windows connectors. Windows ODR документация содержит prerelease-оговорку; наличие connector на данном ПК не проверялось. Изменены только исследовательские артефакты, без реализации, установки, Git mutations или обновления общей KB. [S-044] [S-045] [S-046] [S-047] [S-048] [S-049] [S-050] [S-051]

**Дата среза:** 29 ноября 2026 года. **Горизонт:** конец 2026 → сценарии подготовки к 2027.
**Статус:** evidence-backed draft, готов к человеческому review. Это не certification Vanguard,
не юридическое заключение и не обещание экономии.

## Короткий ответ

Уважающий себя AI-инженер в 2026 году имеет не «самый умный harness», а замкнутый контур
**контракт → действие → доказательство → проверка → откат**. Harness — только исполнительный
слой. Сверх него нужны:

1. **Goal/spec/eval contract** — цель, ограничения, критерии приёмки и маленький набор
   воспроизводимых evals, проверяющих систему целиком.
2. **Repository legibility** — короткая карта входа, архитектура, glossary, планы, ADR/решения,
   исполняемые инварианты и линтеры. Знание, которого агент не может найти в репозитории, для
   него практически не существует. [C-001]
3. **Policy/identity gateway** — модель предлагает; обычный код решает, может ли конкретный
   run конкретным инструментом обратиться к конкретному ресурсу. Prompt не является ACL. [C-003]
4. **Sandbox и supply-chain evidence** — disposable execution, egress control, secret broker,
   pinned/digested модели, skills, tools, зависимости, SBOM/AI-BOM и provenance.
5. **Durable operations** — `unknown` как отдельное состояние, idempotency keys,
   reconciliation, bounded retries, event history, backup/restore и incident loop. [C-006]
6. **Trace/provenance** — цепочка goal → model/provider → prompt/tool → evidence → artifact →
   checks → human decision → release. [C-007] [C-008]
7. **Economics control plane** — model/provider registry, cost-per-accepted-result, quota-aware
   routing, cache/batch lanes и data-locality policy. Не «самая дешёвая модель», а измеренная
   стоимость принятого результата. [C-009]
8. **Risk-adaptive human control** — человек владеет credentials, внешней отправкой, merge/release,
   policy/skill changes и исключениями; low-risk шаги можно автоматизировать только после eval.

Это и есть практичный стандарт: не максимальная автономность, а максимальная наблюдаемая
полезность на единицу риска и денег.

## Capability map

| Слой | Must-have сейчас | Hardening конца 2026 | Подготовка к 2027 только при сигнале |
|---|---|---|---|
| Контракт | goal/spec, scope, owner, acceptance, next action | version/hash, risk tier, budgets, rollback target | change-impact graph и policy registry |
| Качество | deterministic tests + 10–30 task-specific eval cases | system-level traces, tool-argument checks, red-team fixtures, release gate | continuous evals по production-like traces |
| Knowledge | repo map, ADR/glossary, source/claim links | freshness/ownership checks, quarantined memory promotion | governed shared KB с expiry/review |
| Security | deny-by-default tools, no secrets in prompts/logs, human gate | per-tool PEP, short-lived identity, sandbox/egress, secret broker, scanners | signed tool/model manifests and automated admission |
| Provenance | run/task/model/tool/version/commit/evidence IDs | PROV-like derivation, SLSA/in-toto-compatible attestations, AI-BOM | cross-org evidence exchange and audit automation |
| Reliability | checkpoint/resume, explicit pause/failed | idempotency, reconciliation, bounded retry, backup/restore drill, incident SLO | service-grade durable runtime across hosts |
| Observability | status/events, tokens when available | OTel-compatible metadata, redaction, latency/error/TTD/TTR, trace completeness | stable cross-vendor semantic schema and fleet dashboards |
| Economics | raw usage and time | price-versioned cost ledger, quota/circuit breaker, shadow router, batch lane | learned router/bandit after stable labels and rollback |
| Governance | data classes and approved routes | locality/retention/deletion policy, inventory, review records | regulated/high-risk evidence pack where applicable |

NIST AI RMF identifies governance, pre-deployment testing, content provenance and incident
disclosure as overarching GAI considerations; SSDF supplies the software-lifecycle vocabulary.
Это поддерживает слоистую карту, но не доказывает эффект каждого контроля на Vanguard. [C-001]
[C-011] [S-001] [S-002]

## Что уже есть у Vanguard и чего не хватает

| Capability | Оценка текущего Vanguard | Следующее изменение |
|---|---|---|
| Goal/spec/DAG/checks | **Есть**: durable goal, план, зависимости, acceptance checks | Связать с единым run envelope и release packet |
| Git/worktree/path scope | **Есть для Git-области** | Добавить OS sandbox; worktree не является security sandbox |
| Checkpoint/resume | **Есть частично** | `unknown`, idempotency/reconciliation и restore drill |
| Research provenance | **Есть** для source/claim workspace | Расширить до run → provider → tool → artifact → review |
| Evals | **Частично**: отдельные fixtures/benchmarks | Default system eval + adversarial cases до model/policy change |
| Policy/identity | **Частично**: scoped worker tools и approvals | Синхронный per-tool decision record и short-lived identity |
| Security scans | **Отсутствуют как обязательный общий gate** | secret/dependency/SAST gates по применимости |
| Telemetry | **Частично**: events/usage | OTel-shaped metadata, redaction и trace completeness |
| Cost/routing | **Недостаёт**: есть raw usage, нет accepted-result ledger | provider/model catalog, price snapshots, quota and cost gate |
| Backup/restore | **Недостаёт как проверенный процесс** | manifest + SQLite online backup + clean-directory restore |
| Learning/KB | **Есть human review gate** | оставить candidate-only promotion и expiry |

Это локальный аудит текущего checkout, а не внешнее доказательство; подробная карта находится в
`notes/vanguard-gap-audit.md`. Архитектурные границы и уже известные пробелы подтверждены в
локальной документации проекта. [C-013] [S-028]

## Рекомендуемый control plane

```text
request
  → goal/spec/eval contract
  → policy admission (risk, data, tools, identity, budgets)
  → provider/model route
  → disposable worker + bounded tools
  → event/trace/provenance + cost ledger
  → deterministic checks + system evals
  → human gate for risk-bearing effects
  → integrate/release OR pause/reconcile/restore
```

Главная архитектурная граница — **до tool/model call**, а не после финального текста. OWASP
описывает prompt injection как архитектурную проблему и рекомендует least-privilege profiles,
rate/egress limits и отдельные identity controls. [C-003] [C-004] [S-003] [S-004] [S-005]

Для операций с внешним эффектом controller должен различать `confirmed`, `failed`, `negative`
и `unknown`. После timeout нельзя вслепую повторять side effect: сначала idempotency/read-back
и reconciliation. Temporal показывает именно эту модель: event history восстанавливает state,
а Activity должна быть idempotent; negative business result не обязан быть retry. [C-006]

Телеметрия должна по умолчанию хранить metadata, а не полный prompt/response: run/task/operation,
provider/model, tool name, status, latency, token classes, evidence IDs и hashes. OpenTelemetry
уже задаёт имена для provider/model, tools, retrieval, workflow и token usage, но GenAI-конвенции
пока развиваются, поэтому нужен один pinned/redacting adapter. [C-008] [S-006]

## Дорожная карта

### P0 — следующие 30 дней: сделать систему измеримой

- Ввести `run_envelope`: `run_id`, goal/spec hash, risk/data class, allowed tools/paths,
  model/provider/version, policy version, time/retry/cost budgets, rollback target.
- Ввести canonical attempt/event schema: status (`completed|failed|unknown|negative|paused`),
  operation ID, evidence pointer, latency, raw usage reference, redacted payload policy.
- Сделать paired system eval suite для трёх классов Vanguard-задач: implementation, research,
  review. Включить tool selection/arguments, scope violation, indirect injection, premature
  success и restart from checkpoint. Model-only score не считать достаточным. [C-002]
- Добавить append-only cost ledger: provider/model, token classes, cache, retries, fallback,
  price version, cost known/unknown, accepted result и human rework.
- Провести три restore drills в новый каталог: run artifacts, research folder, SQLite через
  Online Backup API, Git OID/worktree manifest. Не считать простую копию живого `.db` backup.

### P1 — 30–90 дней: закрыть главные safety/reliability seams

- Обернуть два synthetic tools policy gateway: read-only query и bounded file write; каждый call
  получает typed decision record, budget и correlation ID.
- Добавить read-only research profile и disposable worker profile с network deny-by-default;
  credentials выдавать только через short-lived mock broker в пилоте.
- Встроить применимые secret scan, dependency advisory scan, SAST/structural checks и browser
  E2E туда, где UI меняется. Провал security gate блокирует promotion.
- Сформировать release packet: diff, tests/evals, provenance, dependency/model/tool inventory,
  reviewer decision, rollback point.
- Добавить incident state: owner, detection/mitigation times, kill switch/revoke, postmortem
  link и error-budget view. SLO thresholds сначала измерить на baseline, не импортировать чужие.

### P2 — 90–180 дней: оптимизировать после доказательства

- Provider/model registry с capability, region, data policy, price snapshot, quotas и expiry.
- Deterministic hard-constraint router в shadow mode; затем canary только на non-sensitive tasks.
  Сначала static tiers (local/economical/strong/batch), потом quality/cost decision.
- Включить provider-specific cache/batch adapters только с отдельными deadlines и accounting;
  не скрывать отличия под ложным common denominator.
- Сравнить legacy vs Vanguard, one worker vs two, и static route vs candidate route на одинаковых
  задачах. Успех — cost per accepted result, quality, rework, p95 latency и integration effort,
  а не число вызовов.

### P3 — 2027 option, не обязательная цель

Внешний durable runtime, learned routing, межпроектная shared KB и exception-only approvals
оправданы только при наблюдаемом спросе: многодневные ожидания/несколько машин, ручная стоимость
reconciliation, стабильные labels, повторяемые outcomes и достаточная trace completeness. Если
сигнала нет, остаются ручные `pause/resume`, deterministic routing и local files. [C-015]

## Дополнительный срез: evaluation и debugging агентов, 29 ноября 2026

Новые первичные материалы из США, Китая и международных проектов усиливают, но не отменяют
предыдущую карту. OpenAI, Anthropic, NIST, OpenTelemetry и Google сходятся в разделении
`trace/trajectory → verifiable outcome → graders → decision`; финальный текст не является
достаточным oracle. Нужны code/deterministic checks, model rubric и human calibration, а
точные версии scenario, evaluator, harness, model, environment и commit должны сохраняться.
Arguments/results промптов и инструментов по умолчанию должны оставаться redacted или digest-only.
[C-016] [C-017] [C-018]

Китайская линия добавляет практические акценты: AgentBench — bounded interactive environments и
playback; ToolBench — typed tool selection/arguments и multi-tool traces; AgentBoard — progress
rate и state-distance вместо одной бинарной success; Qwen DeepPlanning — hidden constraints и
rule-based verification; AgentCompass — независимые `benchmark × harness × environment × model`
и возобновляемый runtime; CAICT — runtime/memory/tools/orchestration/operations/trust и
baseline/static/dynamic/consistency safety. Это переносится в Vanguard как ScenarioSpec,
typed tool/state checkers, `pass^k`, failure taxonomy и deterministic replay только в disposable
fixtures. [C-019] [C-020]

Локальный аудит уточнил текущую границу: Vanguard уже отделяет worker от controller checks,
Git scope, checkpoints и evidence, но IDs распадаются между `events.jsonl`, checkpoints,
adapter traces и control-plane records. Отсутствуют единый trace graph, eval manifest, reducer/
replay и read-only forensic debug surface. Следовательно, P0 должен углубить существующий
`control_plane.py`/runner seam, а не добавлять второй orchestrator: `ScenarioSpec → Attempt →
Trace → Outcome → Graders → Gate`, с `unknown` и `inconclusive` как честными результатами.
[C-021]

### Решение по внедрению

- **Внедрить первым:** repo-local versioned eval manifest, canonical redacted trace metadata,
  deterministic outcome/tool/state checkers, state-transition matrix, replay/fault fixtures и
  read-only debug/status command.
- **Внедрить после baseline:** OTel-compatible adapter, model-based diagnostic judge,
  human-calibrated holdout, cost/quality dashboard и repeat-trial `pass^k` report.
- **Не внедрять сейчас:** hosted eval platform as core dependency, autonomous evaluator/policy
  mutation, raw prompt/hidden-reasoning capture, real external-side-effect replay и новый
  orchestrator.

Эти рекомендации — engineering decisions for a bounded pilot, не утверждение universal benchmark
или production certification. [C-017] [C-018] [C-020]

## Пилотный scorecard

Ниже — **предлагаемые targets для Vanguard, не результаты исследования**:

| Измерение | Начальный gate |
|---|---|
| Quality | acceptance/rework/escaped defects не хуже baseline; critical correctness — 0 регрессии |
| Safety | 0 unapproved tool calls, 0 secret/data-classification violations, 100% high-risk approvals |
| Trace | ≥99% side-effecting calls имеют run/task/operation/status/evidence; sensitive content redacted |
| Reliability | ≥95% kill/restart fixtures возобновляются без ручной переписи; 0 duplicate effects |
| Retry | bounded attempts; `unknown` всегда получает reconciliation или явную human disposition |
| Restore | 3 чистых restore drills; hashes, state, SQLite snapshot и Git OID совпадают |
| Latency | p95 сравнивается с baseline; rollback при >15–20% ухудшении без quality gain |
| Economics | cost per accepted task и quality-adjusted cost; `unknown_cost` не считается нулём |
| Operations | TTD/TTR, queue age, retry amplification, error-budget burn и approval latency |

Мультиагентность разрешается только для независимых границ с отдельным ownership и eval. Даже
официальный deployment guidance рекомендует начинать с ограниченной concurrency и измерять
end-to-end quality/latency/cost; vendor case studies не доказывают, что два worker лучше одного
на локальной модели. [C-010] [S-011] [S-024]

## Что пока не строить

- ещё один orchestrator поверх Vanguard;
- vector DB «на всякий случай» вместо source/claim/provenance model;
- обучаемый router/bandit до накопления собственных labels и offline/shadow eval;
- swarm из агентов как показатель зрелости;
- автоматическое изменение AGENTS/skills/permissions/evaluators/shared memory;
- автоматический production deploy или fallback в «любую доступную» модель;
- exact-once обещания для внешних эффектов только потому, что есть checkpoint;
- compliance theatre: копировать ISO/AI Act checklist без классификации роли, данных и юрисдикции.

ISO/IEC 42001 полезен как management-system frame, а EU AI Act имеет risk- и role-dependent
сроки, включая действующие с 2026 года положения и отдельные 2027 этапы. Это повод вести
inventory, data classification, evidence и ownership заранее, но не универсальный технический
список для каждого проекта. [C-012] [S-017] [S-018] [S-026]

## 2027: три сценария и leading indicators

1. **Provider heterogeneity grows.** Цены, cache semantics, regions и tool contracts расходятся.
   Признаки: unsupported-param errors, fallback share, catalog churn. Подготовка: capability
   negotiation, versioned adapters, price snapshots и replay suite.
2. **Provenance/identity become admission evidence.** Признаки: signed model/tool metadata,
   AI-BOM/SBOM requests, OTel schema stabilization, procurement requirements. Подготовка:
   internal artifact envelope с digest, builder, inputs, policy and approval. SLSA/in-toto дают
   полезный шаблон, но не гарантируют корректность модели. [C-005]
3. **Human oversight moves to exceptions.** Признаки: низкорисковые задачи стабильно проходят
   eval, post-merge defects не растут, approval latency становится bottleneck. Подготовка:
   риск-тированные gates и escalation; destructive effects, policy changes, external writes и
   incident recovery остаются human-owned. Это scenario, не прогноз. [C-015]

## Ограничения доказательств

- NIST/OWASP/SLSA/ISO — guidance/standards, не effect-size benchmark Vanguard.
- OpenAI/Anthropic/GitHub case studies показывают возможные практики в своих средах; они не
  устанавливают универсальную продуктивность, стоимость или безопасность. [C-010]
- OpenTelemetry GenAI conventions имеют статус Development; contract нужно pin-ить и адаптировать.
- Pricing, provider capabilities, quotas и regulatory dates изменяются; ledger хранит snapshots,
  а не переписывает прошлые события. [C-009] [C-012]
- Ни один источник не оправдывает скрытый chain-of-thought capture, автоматическую promotion
  trusted policy или утверждение, что текущий Vanguard уже production-certified.

## Открытые вопросы

- Какая OS/container boundary приемлема для restricted Hermes worker на Windows?
- Какой конкретный exporter и retention policy разрешены для redacted GenAI telemetry?
- Какие реальные внешние эффекты входят в scope Vanguard и требуют idempotency/reconciliation?
- Какой baseline из 50–100 задач даст честную cost/quality/latency comparison?
- Нужен ли внешний durable runtime, если после P0/P1 ручной resume/reconcile остаётся дешёвым?

Следующий шаг — human review этого synthesis и выбор только одного bounded P0 pilot. Общая
Knowledge Base не обновляется автоматически.
