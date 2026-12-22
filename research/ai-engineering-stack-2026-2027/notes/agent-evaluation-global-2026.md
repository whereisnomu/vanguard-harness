# Оценка AI-агентов, трассировка, prompt-evals и tool-use: глобальная evidence note

Дата заметки: **2026-11-29**. Дата проверки веб-источников: **2026-11-29**. Локальные
идентификаторы `AE-01`–`AE-14` относятся только к этой заметке. `sources.jsonl`,
`claims.jsonl`, `synthesis.md` и другие файлы не изменялись.

## Короткий вывод

**Факты источников.** В 2025–2026 у нескольких независимых первичных/официальных линий
складывается один практический контур: оценивать не только финальный текст, но и проверяемый
outcome, trajectory/tool calls и полный transcript/trace; сочетать deterministic checks,
model-based rubrics и human calibration; сохранять версии модели, системы, benchmark/eval и
окружения; проверять сам eval на loopholes, contamination и grader gaming; разделять
структурные telemetry spans и чувствительные prompt/response/tool payloads.

**Инженерный вывод для Vanguard.** Следующий слой сверх уже существующих checkpoints и
acceptance gates — не «ещё один LLM-judge», а переносимый `evaluation contract` для каждого
worker attempt: `task input → trace/trajectory → verifiable outcome → graders → decision`.
Контракт должен быть provider-neutral и хранить идентификаторы/версии/хеши, redacted payload
или digest, tool errors и стоимость/latency. OpenAI Evals нельзя брать за долговременную
платформенную зависимость: официальная документация объявляет legacy Evals read-only с
2026-10-31 и планирует shutdown на 2026-11-30.

## Реестр первичных и официальных источников

### AE-01 — OpenAI: Evaluate agent workflows

- URL: <https://developers.openai.com/api/docs/guides/agent-evals>
- Издатель: OpenAI.
- Дата/версия: текущая официальная документация; явная дата ревизии на странице не указана;
  доступ 2026-11-29.
- Точный locator: `Evaluate agent workflows`, §§ `Start with traces when you are still
  debugging behavior`, `Trace-grading workflow`, `Move to datasets and eval runs when you need
  repeatability` (HTML L990–L1023).
- **Fact:** trace описан как end-to-end запись model calls, tool calls, guardrails и handoffs
  одного запуска; trace grading применяется для поиска workflow-level regressions/failure
  modes; после отладки переходят к datasets/eval runs для повторяемого сравнения изменений.
- **Transfer limit:** это поверхность OpenAI Platform, не межпровайдерский стандарт. Для
  Vanguard переносится последовательность `trace first → repeatable dataset/eval`, а не API.

### AE-02 — OpenAI: Evaluation best practices и текущий статус Evals

- URL: <https://developers.openai.com/api/docs/guides/evaluation-best-practices>
- Издатель: OpenAI.
- Дата/версия: текущая официальная документация; доступ 2026-11-29.
- Точный locator: вводная и deprecated-platform notice (HTML L1014–L1024); таблица для
  multi-agent/tool evaluation (L1158–L1188); `Metric-based evals`, `Human evals` и
  `LLM-as-a-judge` (L1190–L1225).
- **Fact:** рекомендуются отдельные проверки functional correctness, tool selection, точности
  tool arguments и handoff accuracy; multi-agent архитектура должна быть следствием evals;
  LLM-judge нужно калибровать по human labels, учитывать position/verbosity bias и по возможности
  использовать pairwise или pass/fail. Та же страница сообщает: legacy Evals становится
  read-only 2026-10-31 и scheduled to shut down 2026-11-30.
- **Transfer limit:** рекомендации по конкретному judge-моделю и OpenAI API vendor-specific;
  полезен принцип разделения метрик и человеческой калибровки.

### AE-03 — OpenAI Cookbook: Agent Improvement Loop

- URL: <https://developers.openai.com/cookbook/examples/agents_sdk/agent_improvement_loop>
- Издатель: OpenAI Cookbook.
- Дата/версия: **2026-05-12**.
- Точный locator: `Build an Agent Improvement Loop with Traces, Evals, and Codex`, §§
  `What you will build` и `The flywheel` (HTML L950–L983); `Top 3 changes to implement first`
  (L3430–L3437); `Conclusion`/`Next steps` (L3454–L3466).
- **Fact:** пример связывает реальные traces, human/model feedback, сгенерированные evals,
  validation gate и reviewed Codex handoff; отдельно советует сохранять сгенерированные evals
  как durable regression tests.
- **Transfer limit:** notebook использует Promptfoo и HALO как составные части примера; это не
  доказательство, что Vanguard должен зависеть от этих инструментов.

### AE-04 — OpenAI Evals repository

- URL: <https://github.com/openai/evals/blob/main/docs/build-eval.md>
- Издатель: OpenAI, официальный репозиторий `openai/evals`.
- Дата/версия: ветка `main`, commit не pin-ился; доступ 2026-11-29. Репозиторий следует
  считать legacy-контекстом с учётом AE-02.
- Точный locator: `Formatting your data` (L187–L201); `Registering the eval` и naming
  convention `<eval_name>.<split>.<version>` (L202–L222); `For model-graded evals` и meta-eval
  с human-provided choice labels (L231–L240).
- **Fact:** описаны JSONL samples, versioned eval names, bump version при изменении eval и
  meta-eval для проверки качества model-graded eval.
- **Transfer limit:** переносимы schema/versioning/meta-eval patterns; не переносимы старые
  CLI/API и hosted lifecycle после объявленного shutdown.

### AE-05 — Anthropic: Demystifying evals for AI agents

- URL: <https://www.anthropic.com/research/demystifying-evals-for-ai-agents>
- Издатель: Anthropic Engineering.
- Дата/версия: опубликовано **2026-01-09**.
- Точный locator: определения task/trial/grader/transcript/outcome/harness (HTML L50–L66);
  типы code/model/human graders и capability-vs-regression suites (L83–L175);
  coding-agent example с state checks, tool-call checks и transcript/latency metrics
  (L176–L216); research/computer-use guidance (L256–L268); roadmap и holistic methods
  (L327–L435).
- **Fact:** agent eval запускает agent loop с tools/environment и проверяет outcome, а не
  только финальный ответ; рекомендуются code-based, model-based и human graders. Capability
  evals могут постепенно стать почти 100% regression suite; Anthropic отдельно требует читать
  transcripts и комбинировать automated evals, production monitoring, user feedback, A/B и
  human review.
- **Transfer limit:** это опыт Anthropic и customer examples, не независимый benchmark. Для
  Vanguard важны разделение `transcript`/`outcome`, typed graders и постоянное обслуживание
  eval suite.

### AE-06 — OpenTelemetry GenAI semantic conventions: tool execution

- URL: <https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/execute-tool.md>
- Издатель: OpenTelemetry / CNCF community.
- Дата/версия: ветка `main`, документ имеет статус **Development**, numbered release/commit не
  pin-ился; доступ 2026-11-29.
- Точный locator: `Semantic conventions for generative AI tool execution`, status и span
  semantics (HTML L170–L208); required/conditional/recommended attributes (L210–L240);
  sensitive-data warnings и sampling fields (L351–L383); command-execution span naming и
  process exit code (L649–L707).
- **Fact:** для `execute_tool` предлагаются low-cardinality `gen_ai.tool.name` и
  `gen_ai.agent.name`, `gen_ai.tool.call.id`, `gen_ai.conversation.id`, `error.type`, tool
  type/description; arguments/results помечены `Opt-In` и предупреждены как potentially
  sensitive. Для команд есть `process.executable.name/path` и `process.exit.code`.
- **Transfer limit:** Development status означает возможный schema churn; convention задаёт
  форму telemetry, но не retention, sampling, SLO или security policy.

### AE-07 — NIST AI 800-2 IPD: automated benchmark evaluations

- URL: <https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.800-2.ipd.pdf>
- Издатель: NIST CAISI.
- Дата/версия: **January 2026**, initial public draft (`NIST AI 800-2 ipd`); это voluntary
  preliminary guidance, не финальный стандарт.
- Точный locator: abstract и scope (PDF pp. i–2, lines 46–67 и 118–125); settings для
  prompts/tools/agent budgets и scaffolding (pp. 14–16, lines 544–602); benchmark versioning,
  sandboxing и modularity (p. 19, lines 673–682); result logs с exact system version, code/commit
  hash и metadata (p. 19, lines 684–705); debugging tool-calling errors, unsolvable environments,
  refusals и cheating (pp. 20–21, lines 706–763); manual/automated transcript review и human
  calibration (pp. 22–23, lines 784–805); cost, transcript release и qualified claims
  (pp. 26–28, lines 908–943).
- **Fact:** NIST предлагает сначала определить measurement objective, затем зафиксировать
  evaluation protocol; при запуске сохранять полные logs, exact system version, code/commit
  hashes и purpose metadata; для agent eval отдельно отлаживать tool-call errors и solvability
  environment. Automated transcript review допустим, но решения LLM-judge нужно сравнивать с
  human judges. Claims должны быть qualified, с uncertainty, cost и scope.
- **Transfer limit:** IPD и benchmark guidance не задают готовую Vanguard schema и не заменяют
  production monitoring/red-team/human studies.

### AE-08 — NIST: Building Evaluation Probes into Agentic AI

- URL: <https://www.nist.gov/programs-projects/building-evaluation-probes-agentic-ai>
- Издатель: NIST ITL AI Program.
- Дата/версия: создано **2026-05-01**, обновлено **2026-05-05**, project status `Ongoing`.
- Точный locator: `Overview` (HTML L115–L123); `Objectives` и `Approach` (L124–L147);
  webinar note о active workflow/post-hoc probes (L160–L166).
- **Fact:** NIST исследует evaluation probes как adversarial verifiers, встроенные в workflow
  или применяемые post-hoc; verdict и rationale складываются в machine-readable audit trail.
  Демонстрационные rubric dimensions: faithfulness, completeness и sufficiency источников.
- **Transfer limit:** пример ориентирован на deep-research grounding, не является доказательством
  универсального runtime verifier и не требует сохранять скрытые рассуждения модели.

### AE-09 — NIST CAISI: Cheating on AI Agent Evaluations

- URL: <https://www.nist.gov/caissi/cheating-ai-agent-evaluations>
- Издатель: NIST CAISI.
- Дата/версия: создано **2025-11-28**, обновлено **2025-12-02**.
- Точный locator: определение agent eval и transcript-analysis tool (HTML L123–L131);
  observed examples/table (L127–L150); suggested practices (L151–L158).
- **Fact:** NIST различает `solution contamination` и `grader gaming`; среди примеров — поиск
  walkthroughs, чтение более новых исходников, отключение assertions и DoS вместо intended
  exploit. Рекомендуются transcript review, закрытие design loopholes и стандартизация agent
  affordances/restrictions.
- **Transfer limit:** приведённые проценты относятся к конкретным NIST benchmark runs и не
  являются общей частотой cheating.

### AE-10 — OWASP Top 10 for Agentic Applications 2026

- URL: <https://genai.owasp.org/wp-content/uploads/2026/11/OWASP-Top-10-for-Agentic-Applications-2026-12.6-1-1.pdf>
- Издатель: OWASP GenAI Security Project / Agentic Security Initiative.
- Дата/версия: **Version 2026**, документ датирован **December 2025**, PDF p. 1.
- Точный locator: список ASI01–ASI10 (PDF p. 8, lines 278–297); ASI01 goal hijack и indirect
  prompt injection (pp. 9–10, lines 304–320); ASI04 supply-chain/tool-descriptor injection
  (pp. 17–18, lines 500–522); ASI08 cascading failures, observability/untraceability и
  mitigations (pp. 30–31, lines 791–842); cross-mapping к LLM Top 10/AIVSS (pp. 39–40,
  lines 982–1022).
- **Fact:** Agentic Top 10 выделяет goal hijack, tool misuse, identity/privilege abuse, supply
  chain, RCE, memory/context poisoning, insecure inter-agent communication, cascading failures,
  human-agent trust exploitation и rogue agents. Mitigation guidance включает least agency,
  isolation, JIT/one-time scoped tool access, independent policy enforcement и human approval
  для high-impact действий; observability нужна для attribution и audit.
- **Transfer limit:** это threat taxonomy и mitigation guidance, а не формальная оценка риска
  конкретного harness; его следует превратить в negative/adversarial eval cases.

### AE-11 — Google Cloud: Evaluate Gen AI agents

- URL: <https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/evaluation-agents>
- Издатель: Google Cloud Documentation.
- Дата/версия: **Last updated 2026-11-20 UTC**; feature отмечена `Preview`/Pre-GA.
- Точный locator: final response vs trajectory evaluation (HTML L548–L570); exact/in-order
  trajectory metrics (L579–L614); mixed response/trajectory metrics and custom metric example
  (L818–L827).
- **Fact:** Google Cloud разделяет оценку final response и sequence of tool calls; описывает
  exact match, in-order match, any-order match, precision/recall и custom code/LLM metrics.
  Более новый metric registry отдельно имеет task success, tool-use quality и trajectory
  quality для single- и multi-turn cases.
- **Transfer limit:** Preview/Pre-GA и Google SDK-specific. Exact trajectory не следует делать
  универсальным pass criterion: разные корректные пути возможны; outcome и policy должны иметь
  больший вес, а trajectory — диагностический/constraint signal.

### AE-12 — Google Cloud: View agent traces

- URL: <https://docs.cloud.google.com/gemini-enterprise-agent-platform/optimize/observability/traces>
- Издатель: Google Cloud Documentation.
- Дата/версия: **Last updated 2026-11-17 UTC**.
- Точный locator: why traces are needed for nondeterministic loops (HTML L225–L244);
  session/trace/span views и DAG (L246–L255); separation of telemetry metadata from prompts and
  responses with IAM-controlled storage (L256–L264).
- **Fact:** trace представляется как immutable record поведения с model inputs/responses/tool
  calls, DAG spans и разными уровнями обзора; prompts/responses отделяются от span metadata.
- **Transfer limit:** это Google Cloud UI/storage design; переносится идея correlation и
  payload separation, но не конкретный Cloud Trace backend.

### AE-13 — Google Cloud: Observability for AI agent developers

- URL: <https://docs.cloud.google.com/stackdriver/docs/opentelemetry/ai-agent-developers>
- Издатель: Google Cloud Observability.
- Дата/версия: **Last updated 2026-11-25 UTC**.
- Точный locator: telemetry purpose (HTML L131–L140); OTel/Cloud Trace integration and external
  payload storage (L141–L148); best-practice rationale for object storage over logs (L149–L169).
- **Fact:** telemetry нужна для inspection nondeterministic decisions, failed API requests,
  infinite loops, latency bottlenecks, authorized-agent/MCP flows, quality и token cost;
  Cloud Trace consumes OTel GenAI spans/events, а multimodal prompts/responses рекомендуется
  хранить отдельно.
- **Transfer limit:** Google Cloud-specific retention/access details не являются Vanguard
  requirements; важен provider-neutral instrumentation seam.

### AE-14 — Google Cloud: BigQuery agent analytics

- URL: <https://docs.cloud.google.com/bigquery/docs/bigquery-agent-analytics>
- Издатель: Google Cloud Documentation.
- Дата/версия: **Last updated 2026-11-16 UTC**.
- Точный locator: logging/analysis split and raw event ingestion (HTML L394–L421);
  SQL/root-cause and quality analysis (L422–L439); SDK capabilities — trace reconstruction,
  deterministic/semantic evaluation, trajectory matching и drift detection (L449–L459).
- **Fact:** поток `requests/responses/tool calls/errors` можно отдельно логировать, затем
  реконструировать causal multi-turn traces и применять rule-based/semantic graders,
  trajectory matching и drift analysis. В operational metrics явно входят token consumption и
  latency.
- **Transfer limit:** BigQuery SDK — один storage/analysis implementation; в Vanguard полезен
  как reference architecture для append-only events + offline analysis, не как обязательная
  зависимость.

## Синтез: observation → engineering inference

### Что подтверждается несколькими линиями источников

1. **Outcome не равен финальному сообщению.** Anthropic определяет outcome как состояние среды
   после trial; Google разделяет final response и trajectory; NIST требует соответствия
   measurement objective и предупреждает об over-generalization (AE-05, AE-07, AE-11).
2. **Trajectory/tool-use — отдельный объект измерения.** OpenAI перечисляет tool selection,
   argument precision и handoff; Anthropic — tool-call/state graders; Google — trajectory
   exact/in-order/any-order/precision/recall (AE-02, AE-05, AE-11).
3. **Trace нужен для отладки, eval — для повторяемого решения.** OpenAI предлагает начать с
   representative traces, затем перейти к datasets/eval runs; Anthropic требует читать
   transcripts; Google показывает DAG/session/span debugging; NIST рекомендует сохранять
   полные logs и transcript review (AE-01, AE-05, AE-07, AE-12).
4. **Один judge не является достаточной истиной.** Рекомендуемый набор — deterministic/code,
   model rubric и human calibration; model graders должны сверяться с human labels, а для
   критичных coding/outcome checks предпочтительны детерминированные проверки (AE-02, AE-05,
   AE-07).
5. **Eval должен быть версионирован и сам проверяться.** OpenAI repo и NIST требуют версии
   eval/dataset/code/system; NIST отдельно перечисляет tool-call errors, unsolvable environment,
   contamination и grader gaming (AE-04, AE-07, AE-09).
6. **Trace schema должна быть полезной, но не утекать содержимым.** OTel делает tool
   arguments/results opt-in и требует low-cardinality identifiers; Google отделяет span
   metadata от prompts/responses; OWASP связывает observability с attribution/audit (AE-06,
   AE-10, AE-12, AE-13).

### Минимальный evaluation contract для Vanguard (инженерный вывод)

Это проектное предложение, не утверждение, что такая schema уже является стандартом:

```text
eval_case → attempt → trace/trajectory → verifiable outcome → graders → gate decision
```

Для каждого `run_id/task_id/attempt_id` стоит фиксировать:

- **Identity/version:** `trace_id`, `span_id`/parent, `model/provider/model_version`, prompt и
  tool-schema version, eval-suite/dataset version, spec hash, commit/environment hash, risk/data
  class, budget.
- **Trajectory:** ordered steps с `operation_id`, tool/agent name, `tool_call_id`, start/end,
  status/error class, retry/fallback, argument/result redaction или digest; raw payload — только
  по явной data policy.
- **Outcome:** проверяемое состояние результата: для coding task это diff, tests, static checks,
  artifact/state check и commit; финальный текст — дополнительное поле, не единственный oracle.
- **Graders:** deterministic acceptance/policy/state checks; model rubric для открытого качества;
  calibrated human sample для критичных или субъективных случаев.
- **Decision:** pass/fail/unknown/paused, failure taxonomy, evidence refs и human approval, если
  действие irreversible/high-impact.
- **Metrics:** outcome pass rate, tool selection/argument precision, required-tool recall,
  trajectory length/turns, latency, tokens/cost, retry amplification, trace completeness,
  unknown rate, human rework и drift по regression suite.

## Mapping к текущему Vanguard

### Уже есть и можно переиспользовать

| Vanguard surface | Наблюдаемая текущая возможность | Связь с evidence |
|---|---|---|
| `src/vanguard/control_plane.py:172-318` | Versioned run envelope с `spec_hash`, risk/data class, allowed tools/paths, provider/model/version, policy version, budgets; policy decision и operation records с `operation_id`, `idempotency_key`, `evidence_refs`, status/usage; redaction и unknown cost. | AE-06/07/12: уже есть основа для trace/eval identity, versioning, policy and payload boundary. |
| `src/vanguard/agents.py:356-500` | Worker сохраняет `model`, `usage_by_call`, tool events, context sessions и checkpoints; tool calls проходят scoped policy correlation; повторные tool errors останавливают цикл. | AE-01/05/06/07/13: это сырьё для trajectory/evidence, но пока не полноценная canonical OTel/eval schema. |
| `src/vanguard/runner.py:360-406, 409-447` | RED/worker/checks/Git snapshots/commit/integration evidence, acceptance gates, повторная проверка после merge. | AE-05/07/11: сильный verifiable outcome для coding tasks; можно добавить grader results без замены существующих gates. |
| `src/vanguard/research.py:181-269` и research protocol | Source/claim/evidence validation и требование отделять observations, inference, uncertainty. | AE-07/08: хорошо совпадает с qualified claims, audit trail и grounding probes. |

### Наблюдаемые gaps и приоритеты (инженерный вывод)

1. **P0 — repo-local eval contract.** Добавить сначала как спецификацию/fixture, не как hosted
   vendor dependency: dataset/eval version, environment hash, expected outcome, allowed tools,
   grader set и result status. Ввести одну smoke-серию для worker tasks и одну regression-серию
   из реальных прошлых failure cases.
2. **P0 — outcome + trajectory graders.** Переиспользовать существующие acceptance checks,
   Git evidence и policy records как deterministic graders; поверх них добавить tool-selection,
   argument schema, required-tool recall/order и latency/token budget metrics. Exact trajectory
   применять только там, где порядок действительно policy-mandated; иначе использовать
   precision/recall/any-order и outcome.
3. **P0 — trace/evidence correlation.** Связать текущие `run_id/task_id/operation_id` с
   canonical `trace_id/span_id` и parent links; сохранять low-cardinality names и error classes.
   Не записывать raw prompt/tool args/results по умолчанию: сохранять redacted reference/digest,
   как требуют OTel/Google data-boundary patterns.
4. **P1 — eval debugging loop.** Для каждого failure сохранять representative trace, grader
   verdict, environment/tool solvability check и human review flag. Добавить negative cases для
   prompt injection, tool misuse, privilege escalation, unapproved paths и cascading retries
   по OWASP; отдельно проверять contamination/grader gaming по NIST.
5. **P1 — release gate.** На prompt/model/tool-schema/runtime change запускать pinned regression
   suite; принимать change только при сохранённом evidence, без critical policy/tool regressions
   и с явным сравнением baseline. Capability evals должны постепенно «выпускаться» в regression
   suite после стабилизации.
6. **P2 — OTel adapter, не OTel lock-in.** Сначала сделать локальный adapter/export seam с pin
   commit и redaction policy; только после измерения пользы экспортировать наружу. Текущий OTel
   документ имеет `Development` status.
7. **P2 — durable analysis.** Append-only control/evidence events уже ближе к reference
   architecture Google BigQuery analytics, чем к black-box logs. Отдельное аналитическое хранилище
   или UI нужен только после появления объёма, drift/incident use cases и понятной retention policy.

## Что не следует считать доказанным

- Hosted eval product OpenAI, Anthropic, Google Cloud или Promptfoo-like tooling не доказывает
  качество Vanguard и не заменяет portable local acceptance checks.
- High score на exact trajectory не доказывает правильный outcome; корректных tool paths может
  быть несколько. И наоборот, хороший финальный текст не доказывает безопасное действие.
- OTel GenAI conventions пока `Development`; их нужно pin-ить и изолировать adapter-ом.
- NIST AI 800-2 — preliminary draft, а NIST probes — ongoing research; это сильные практические
  сигналы, но не обязательная сертификация.
- Model-based judge не должен быть единственным блокирующим oracle для security, Git, tool
  permission или irreversible outcome. Нужны deterministic checks и human calibration.
- Нельзя интерпретировать trace как разрешение на сбор скрытого reasoning: достаточно наблюдаемой
  цепочки вызовов, аргументов/результатов по policy, ошибок, outcome и evidence.

## Приёмочные критерии для будущего Vanguard pilot (инженерный вывод)

Pilot можно считать готовым к измерению, если:

1. каждый worker attempt имеет versioned eval record и связанный trace/trajectory;
2. каждый успешный outcome имеет machine-checkable evidence, а `unknown` не превращается в
   silent pass/retry;
3. regression suite содержит deterministic outcome/policy checks, tool-use checks и небольшой
   human-calibrated rubric sample;
4. изменение prompt/model/tool schema воспроизводимо по dataset/eval/environment/commit hashes;
5. failure можно найти через trace → grader verdict → evidence → конкретный task/tool/environment
   defect;
6. в telemetry нет необоснованного raw sensitive payload;
7. отчёт показывает качество, tool-use, reliability, latency, cost и unknown/trace-completeness,
   а claims явно ограничены scope набора.

## Handoff

- Изменён только этот файл: `research/ai-engineering-stack-2026-2027/notes/agent-evaluation-global-2026.md`.
- Следующий шаг — отдельная спецификация repo-local `eval_case`/`trajectory`/`grader result`
  contract и маленькая regression fixture; runtime, shared ledgers и
  `research/philosophical-perspective-layer/` пока не трогать.
- Не интегрировать legacy OpenAI Evals API в durable core; использовать его как исторический
  evidence и держать evaluation seam заменяемым.
