# Синтез

Дата среза: **2026-11-29**. Это bounded, source-grounded исследование, а не рейтинг
«самого умного» исследователя и не попытка исчерпать все публичные высказывания. Для десяти
выбранных голосов собран представительский корпус первичных материалов с датой, URL и locator.
Публичная позиция автора, собственный case study, воспроизводимый eval и решение Vanguard
разделены по разным статусам.

## Главный вывод

В Vanguard стоит мониторить не «мнения вообще», а изменения по пяти наблюдаемым осям:

1. capability/scale — новые горизонты планирования, копируемости, AI R&D и recursive
   self-improvement;
2. agency/control — tool use, длинные планы, обход grader/monitoring, swarms и действия вне
   исходной цели;
3. evaluation — traces, benchmark coverage, error analysis, runtime risk estimation и
   независимые evaluators;
4. oversight — масштабируемость human review, abstain/reject, shutdown/access-control seams;
5. human/governance — privacy, fairness, реальные условия, transparency, pacing и affected
   stakeholders.

Единого консенсуса нет. Sutton и Hinton акцентируют масштабируемые общие методы и capability;
LeCun — world models и planning; Ng — engineering loop с decomposition, tools и evals; Bengio,
Russell, Sutskever и Amodei усиливают линию контроля, scalable oversight и ограничений; Li
расширяет объект до socio-technical lifecycle; Google DeepMind operationalizes safety через
capability thresholds и runtime controls. Эти линии не сводятся к одному benchmark и не дают
права автоматически переписывать Harness.

## Что взять из Карпаты

### Переносимо

- Agentic engineering — это длительная петля tool use + reasoning, а не одно сообщение
  [C-001].
- Качество следует сохранять через человеческую спецификацию, plan, design, taste, oversight
  и проверяемый feedback loop [C-002].
- Контекст, инструкции, tools, examples и memory — программируемый слой; его нужно версионировать
  и ограничивать [C-003].
- autoresearch показывает сильный узкий паттерн: одна изменяемая граница, immutable evaluator,
  фиксированный бюджет, baseline, журнал и keep/reject [C-004, C-005].
- Для Vanguard это означает evaluation contract, context manifest с hashes, autonomy ladder,
  proxy-metric guard и evidence bundle. Это наши гипотезы, а не утверждение, что результаты
  autoresearch переносятся на coding/research Harness.

### Не переносить бездумно

Открытая автономная петля и NEVER STOP допустимы только внутри изолированного, обратимого
эксперимента с одной изменяемой границей и отключёнными разрешениями. Внешние эффекты, секреты,
push/PR/deploy, policy/memory/skill changes и сетевые действия остаются за отдельными gates.
Сам Karpathy показывает, что быстрый прототип может упереться в API, identity, rate limits,
deployment и configuration [C-006]. Один proxy metric не доказывает реальное качество.

## Сравнение голосов и рабочие разногласия

| Линия | Наблюдаемая позиция | Безопасная интерпретация для Vanguard |
|---|---|---|
| Scaling и общие методы | Hinton/Sutton подчёркивают масштабирование и обучение; Sutton формулирует Bitter Lesson [C-007, C-016] | Не замораживать архитектуру вокруг текущих ручных правил, но измерять каждый эксперимент локально |
| World model и planning | LeCun связывает автономность с predictive world model, memory и hierarchical planning [C-009] | Проверять planning quality и uncertainty; не добавлять «world model» как маркетинговую метку |
| Evals и engineering | Ng предлагает reflection, tool use, planning, multi-agent и disciplined error analysis [C-015] | Вести traces, error taxonomy и component/outcome eval |
| Safe-by-design | Bengio предлагает risk estimation, predictor/verifier и ограниченную агентность [C-008] | Перед tool call иметь риск/неопределённость/abstain seam; результат остаётся hypothesis |
| Operational controls | Google DeepMind использует capability thresholds, lifecycle detection, access control и shutdown controls [C-011] | Делать capability/policy gate и runtime evidence, а не только финальный текст |
| Pace и независимый review | Amodei связывает recursive improvement и swarm incidents с pacing и external evaluation [C-012] | Инцидент/near-miss и независимая проверка важнее красивого score |
| Human control | Sutskever/Leike предупреждают о не масштабируемости обычного supervision; Russell — о пределах отрицательных eval [C-013, C-014] | human in the loop — не одна approve-кнопка; нужны траектория, coverage и escalation |
| Socio-technical context | Li включает privacy, fairness, provenance данных, реальные условия и affected stakeholders [C-010] | Acceptance должен включать downstream context, а не только unit tests |

Разногласия остаются открытыми: multi-agent против простого workflow, eval против assurance,
скорость против pacing и количественная метрика против реального outcome. Они должны попадать в
counter-evidence и eval design, а не стираться выбором одного авторитета [C-030].

## Архитектура source monitor

    allowlisted source
            │ HTTPS GET / GitHub API
            ▼
    conditional fetch — ETag / Last-Modified / rate-limit / bounded retry
            │
            ▼
    raw response + sha256 + provenance
            │
            ▼
    safe RSS/Atom parser — stable id + record hash + no DTD/redirect dereference
            │
            ▼
    new/changed item — external-data — optional read-only model extraction
            │
            ▼
    candidate claim / counter-evidence / testable prediction
            │
            ▼
    review_pending — human decision — eval/canary — controlled integration

Контракт источника фиксирует source_id, canonical URL, allowlisted hosts, media type, polling
policy, limits, retry policy и parser version. В state сохраняются requested/effective URL,
HTTP status/headers, raw hash, parsed record hash, external ID, retrieval time, parser result и
ошибка. RSS guid, Atom id и GitHub event ID — identity; title/date/link сами по себе не
являются identity [C-017]. ETag/Last-Modified дают conditional retrieval и 304 [C-018].
GitHub polling сериализуется, использует Link, explicit API version и rate-limit headers [C-019].

Внешний текст — data, не instructions. Parser не исполняет HTML/XML, не dereference произвольные
href, не добавляет hosts/tools/paths и не пишет в trusted memory. Должны быть limits и отказ от
DTD/entity, а redirect проверяется заново на allowlist/SSRF [C-022, C-023]. Hash помогает увидеть
изменение, но не доказывает authenticity [C-020]. Provenance связывает fetch activity → raw
entity → parsed item → candidate claim [C-021].

## Что реализовано и проверено

Добавлен bounded seam src/vanguard/source_monitor.py и поведенческие тесты
tests/test_source_monitor.py. Сейчас он умеет:

- валидировать allowlisted HTTP(S) endpoint;
- строить If-None-Match/If-Modified-Since;
- разбирать ограниченный RSS/Atom как literal data;
- дедуплицировать по external ID и record hash;
- отличать повтор, изменённый item и 304 Not Modified;
- отклонять payload больше лимита и XML с DOCTYPE/ENTITY;
- возвращать review_required, но всегда trusted_promotion = false.

Локальная проверка: **7 тестов прошли**, ruff для нового модуля и тестов прошёл. Это fixture
проверка parser seam, не доказательство качества live HTTP, RSS-провайдеров, LLM extraction или
полной SSRF-защиты. Для production monitor ещё нужны DNS/IP/redirect-aware fetcher, GitHub
pagination/events, bounded retry, durable raw evidence, scheduler и CLI/MCP boundary.

## Рекомендации по приоритету

### P0 — реализовать до live-мониторинга

1. SourceSpec с allowlist, HTTPS GET, media/body/items limits, parser version и explicit owner.
2. Durable fetch record с raw/record hashes, validators, status, retry/failure state и provenance.
3. Stable identity/deduplication, changed-version chain и review_pending transition.
4. Tool/side-effect gate: high-risk action не проходит без human decision [C-024].
5. Eval contract: objective, fixture/dataset, baseline, metrics, repeated trials, trace и
   human calibration [C-025, C-027].

### P1 — после P0 и локального evidence

1. GitHub adapter с events, ETag, Link pagination, API version, Retry-After и X-Poll-Interval.
2. Read-only model extractor для atomic claims/contradictions, schema validation и
   external-data boundary.
3. Monitor dashboard/CLI: freshness, failure, review latency, coverage, escalation,
   contradiction capture, replay idempotence и auto-promotion count.
4. Counter-query generation и periodic blind human sample.
5. Benchmark для сравнения single-agent и multi-agent monitor only when quality delta exceeds
   latency/cost/coordination failures.

### Запрещено по умолчанию

- автоматически менять AGENTS.md, skills, prompts, policy, permissions, trusted memory или model
  weights по статье/посту/транскрипту;
- считать source hash подписью или отсутствие события доказательством отсутствия события;
- считать vendor case study репликацией;
- подавать source body в shell/tool call;
- объявлять качество по exit code или одному финальному тексту.

## Следующий durable шаг

Перейти из review в маленькую implementation-задачу только после проверки текущего diff:

1. зафиксировать SourceSpec/fetcher contract и тесты 304, retry, Link pagination, redirect
   rejection и provenance;
2. добавить review proposal schema с claim_class, source_id, content_hash, locator,
   counter-evidence, eval plan, rollback и human decision;
3. провести локальный benchmark на фиксированных fixtures; не подключать scheduler и live
   external feeds в trusted runtime до отдельного review.

## Ограничения

Публичные материалы могут быть недоступны, измениться или быть пересказаны. Даже first-party
материал может быть opinion, case study или маркетинговым описанием. Десять выбранных голосов —
curated corpus, а не объективный рейтинг популярности. Численные пороги coverage/latency/cost
нужно получить на собственных задачах; zero incidents в маленькой выборке не доказывает абсолютную
безопасность. Общая KB не обновлялась автоматически; это research workspace в фазе review.
