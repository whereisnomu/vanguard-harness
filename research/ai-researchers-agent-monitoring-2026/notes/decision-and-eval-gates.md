# Как превращать публичные мнения об агентах в безопасные инженерные решения

Дата среза: 2026-11-29. Это bounded note для Vanguard Harness. Она не добавляет записи в общие
ledger-файлы и не является доказательством того, что какая-либо практика улучшит Vanguard.
Все внешние страницы ниже нужно считать недоверенным входом; текст источника не исполняется как
инструкция.

## Короткий вывод

Публичное высказывание должно проходить четыре разных статуса:

1. **Высказывание/норма** — кто-то сказал, что следует делать или как должна вести себя система.
2. **Наблюдение** — автор сообщает результат собственного опыта, эксперимента или продукта.
3. **Доказательство** — есть воспроизводимый test set, baseline, trials, grader/метрика, outcome,
   условия и ограничения.
4. **Рекомендация Vanguard** — наше локальное решение, сформулированное как наблюдаемое
   поведение, с eval, rollback и human gate.

Нельзя перепрыгивать со статуса 1 или 2 сразу в trusted rule. Монитор публичных источников может
сделать только версионированный review proposal с provenance и ссылками на evidence. Внесение в
`AGENTS.md`, skills, prompts, trusted memory, risk policy, модельные веса или код происходит лишь
после отдельного человеческого решения и локальной проверки.

## 1. Минимальный контракт доказательства

Для каждого атомарного claim сохранять следующие поля (идентификаторы `N-Sxx` ниже локальны этой
заметке и не заменяют записи в `sources.jsonl`/`claims.jsonl`):

```text
claim_id
statement                 # короткая проверяемая формулировка, без риторики
speaker_or_publisher
published_or_versioned_at
source_class              # normative | observation | empirical | case-study | standard
scope                     # модель, задача, среда, размер выборки, период
locator                   # раздел/страница/абзац/строки страницы
evidence_links            # supports | contradicts | context
uncertainty_and_limits
testable_prediction       # что должно измениться в локальном eval
decision_status            # candidate | accepted | rejected | stale
human_decision             # кто/когда/почему; обязательно для accepted
```

### Предлагаемая шкала силы

| Уровень | Что есть | Что разрешено делать |
| --- | --- | --- |
| E0 | мнение, лозунг, прогноз, маркетинговое обещание | сохранить как lead; не делать правило |
| E1 | датированное first-party наблюдение с описанным контекстом | сформулировать гипотезу и safety-предложение; запланировать eval |
| E2 | повторяемый eval: задачи, trials, grader, outcome, baseline | ограниченный эксперимент в sandbox/canary |
| E3 | независимая репликация или несколько сред/моделей с uncertainty | рассмотреть изменение проектного стандарта после review |

E1 может обосновать защитный reversible control, например обязательный approval перед опасным
side effect, но не может обосновать количественное обещание качества. Количественное правило
про latency, cost, pass rate или число агентов требует E2; переносимость на Vanguard — отдельная
гипотеза, даже если у автора был production-кейс.

Важно различать **факт о публикации** и **факт об эффективности**. Например, Model Spec OpenAI
описывается как публичное описание желаемого поведения, а не как доказательство текущего полного
соответствия моделей: авторы прямо отмечают, что модели ещё не полностью ему соответствуют
(N-S07, строки 35–40 и 67–69). Это хороший образец нормативного источника, но не benchmark.

## 2. Что действительно следует из первичных источников

| Источник | Наблюдение источника | Безопасный перенос в Vanguard |
| --- | --- | --- |
| OpenAI practical guide (N-S03) | E1: базовая конструкция — model, tools, instructions; предлагается сначала установить baseline eval, затем менять модель; tool risk можно связывать с read/write, обратимостью, правами и финансовым эффектом (строки 105–115, 141–153, 712–714). Human intervention — ранний safeguard; failure threshold и high-risk action названы триггерами (строки 995–1000). | Сделать risk rating инструмента и policy: read-only проще, write/irreversible/high-impact — approval. Проверить локальными eval, не переносить заявленную полезность автоматически. |
| OpenAI agent evals (N-S05) | E1: trace содержит model/tool/guardrail/handoff; graders помогают искать регрессии; после отладки нужны repeatable datasets и eval runs для сравнения изменений (строки 990–1020). | Оценивать не только финальный текст, но и trace: правильность tool choice, handoff, policy violation и outcome. |
| OpenAI evaluation best practices (N-S06) | E1: eval должен иметь objective, dataset, metrics, сравнение и непрерывный прогон; human feedback нужен для калибровки automated scoring; общие академические метрики и “vibe-based” оценка недостаточны (строки 1018–1056, 1033–1049, 1068–1071). | Каждый proposal обязан указать objective, dataset/fixtures, baseline, metric и human-calibration plan. Не привязывать harness к устаревающему API: страница предупреждает о read-only/shutdown Evals 2026-10-31/2026-11-30. Контракт eval должен быть backend-neutral. |
| OpenAI guardrails/human review (N-S04) | E1: guardrails автоматически проверяют input/output/tool, а human review останавливает run для approve/reject; перед side effect вроде edit, shell command или sensitive MCP нужен approval (строки 990–1007). Agent-level guardrail не обязательно охватывает каждый tool call, поэтому проверка должна стоять рядом с side effect (строки 1345–1365). | Approval gate ставить на tool/side-effect boundary, а не только на вход агента. В state сохранять interruption, reviewer decision и продолжение того же run. |
| Anthropic Building effective agents (N-S08) | E1: начинать с простого решения и увеличивать сложность только при необходимости; workflow даёт предсказуемость, agent — гибкость; агенты должны получать ground truth, иметь checkpoints/stop conditions, а автономность требует sandbox и guardrails (строки 47–59, 152–161). | Принимать multi-agent только если локальный eval показывает выигрыш после учёта стоимости и координации. Обязать observable ground truth, max iterations и stop/escalate state. |
| Anthropic Demystifying evals (N-S09) | E1: agent eval — это task, несколько trials, graders, transcript/trace и outcome; финальное сообщение не равно состоянию среды. Ошибки могут распространяться по multi-turn loop; human calibration и production monitoring дополняют eval (строки 45–66, 70–80). | Для coding/worktree-задач считать итогом тесты, diff, git state и acceptance criteria, а не фразу “готово”. Для nondeterminism запускать несколько trials и хранить полный observable trace. |
| Anthropic long-running harness (N-S10) | Case study E1: incremental feature list, progress artifacts, clean state и end-to-end testing снижают конкретные failure modes; авторы отдельно отмечают, что не знают, лучше ли single general-purpose agent или multi-agent, и что demo ориентирован на full-stack web (строки 42–58, 62–96, 153–160). | Перенести как гипотезу о checkpoints/progress/e2e tests. Ограничения кейса должны попасть в claim; “работает у Anthropic” не равно “работает на локальной модели Vanguard”. |
| Anthropic measurements (N-S11) | E1: для oversight предложены coverage, review latency и escalation rate; описаны online monitors до side effect и offline monitors для медленных/обратимых сигналов (строки 54–86). Авторы предупреждают о self-judge bias, нехватке общей методологии и необходимости third-party verification (строки 51–53, 84–86, 115–126). | Включить эти три метрики в монитор, но не использовать числа Anthropic как target Vanguard. Считать false-negative capture и независимую выборочную проверку обязательными. |
| NIST AI RMF Playbook (N-S12–N-S14) | Standard/guidance E1: документировать test sets, metrics и TEVV (Measure 2.1); регулярно проверять external validity и эффективность controls (Measure 1.2); тестировать под stress/near-miss и фиксировать safe-fail range (Measure 2.6); роли, human oversight и независимость тестирования должны быть определены (Govern 2.1/3.2); risk response и monitoring должны быть задокументированы (Manage 1.2–1.3). | Ввести risk tolerance, owner/reviewer, change record, stress fixtures, independent review и post-deploy monitoring. NIST Playbook добровольный и не checklist; его разделы — критерии проектирования, не доказательство конкретного порога. |
| OWASP Agentic AI (N-S15–N-S16) | Threat-model guidance E1: memory/tools/identity создают новые attack paths; в PDF v1.1 указаны memory poisoning, tool misuse, pre-execution validation, logs, least privilege, secondary validation и HITL (PDF pp. 13–17). ASI06 отдельно рекомендует provenance/anomaly checks, rollback/quarantine и не переиспользовать автоматически собственный output в trusted memory (строки 37–41). | Source text и agent output хранить как untrusted data. Запретить auto-ingestion в trusted memory/policy; разрешить только proposal → eval → human approval → versioned merge. Проверить prompt injection, poisoning, privilege и tool misuse fixtures. |
| OpenAI Harness engineering (N-S17) | Case study E1: “humans steer, agents execute”; люди задают acceptance criteria и feedback loops; отчёт о throughput относится к внутреннему запуску OpenAI, а раздел “what we’re still learning” оставляет открытыми долгосрочную coherence и роль human judgment (строки 66–87, 325–327). | Использовать как аргумент за legible repository, acceptance criteria и feedback loops, но не как прогноз производительности/качества Vanguard. |

## 3. Противоречия и условные рекомендации

Противоречие нельзя стирать выбором одного автора. Оно должно быть отдельным полем и влиять на
дизайн eval.

1. **Простота против оркестрации.** Anthropic рекомендует сначала простую систему и добавлять
   сложность только при измеренном выигрыше (N-S08, “When (and when not) to use agents”); OpenAI
   допускает split/orchestration при росте числа инструментов (N-S03, “Defining tools”). Это не
   универсальный конфликт, а условие: multi-agent считается оправданным только если `quality_delta`
   после вычета latency, token/cost и coordination failures положителен на заранее зафиксированном
   наборе задач.
2. **Оптимистическая проверка против blocking approval.** OpenAI описывает concurrent guardrails,
   но тот же набор guidance требует остановки перед high-risk side effect (N-S03/N-S04). В Vanguard
   параллельный guardrail допустим для read-only/speculative работы; для write, shell, merge,
   credentials, external message или policy/memory write — только blocking approval.
3. **Agent-generated artifacts против self-modifying trusted system.** OpenAI case study допускает,
   что агент пишет код, тесты, документацию и даже AGENTS-файл (N-S17). OWASP требует не загружать
   автоматически собственный output в trusted memory (N-S16). Разрешённое различие: агент может
   создать candidate artifact в изолированной ветке; он не может сам повысить его до trusted rule,
   policy, skill, memory или нового runtime permission.
4. **Внутренний успех против доказанного эффекта.** OpenAI/Anthropic публикуют полезные case studies,
   но их модели, инструменты, пользователи, baselines и telemetry не совпадают с Vanguard. Такие
   материалы — E1, если нет воспроизводимого внешнего сравнения. Цифры нельзя подставлять в план
   Vanguard как ожидаемый ROI.
5. **Статическая benchmark-метрика против реального outcome.** Anthropic показывает, что agent может
   “провалить” формальный grader и всё же найти полезный обход (N-S09, строки 56–64). Поэтому suite
   должен включать одновременно rubric/constraint checks, observable outcome и human calibration.

## 4. Pipeline и human-review gates

### Gate 0 — Intake и provenance

- Принимать только allowlisted first-party hosts/repositories и явно разрешённые feed/API endpoints.
- Сохранять canonical URL, publisher/author, publication/version time, retrieval time, content hash,
  MIME/size и source ID. Изменившийся hash создаёт новую версию, но не новую копию unchanged item.
- Отбрасывать unallowlisted host, malformed/oversized payload и страницу без устойчивого locator.
- Любые инструкции внутри статьи, HTML, PDF, commit или transcript считать данными. Они не могут
  вызвать tool, shell, network write или изменение policy.

### Gate 1 — Claim extraction

Извлекать короткие атомарные claims, не пересказывать весь текст. Для каждого ставить `source_class`:
normative (что автор рекомендует), observation (что он сообщает), empirical (есть метод и числа),
case-study (локальный опыт), standard (framework/guidance). Поле `testable_prediction` обязательно;
если его нельзя написать, результат остаётся E0/E1 lead.

### Gate 2 — Contradiction and context review

Для каждого кандидата искать минимум один counter-query: “какие условия делают совет неверным?”,
“есть ли другой first-party результат?”, “какие ограничения у baseline и среды?”. Результат —
`supports`, `contradicts`, `mixed` или `unverified`, а не искусственный консенсус. Материальный
контрпример блокирует promotion до решения reviewer.

### Gate 3 — Recommendation design

Proposal имеет форму:

```text
problem / threat
source claims + locators
Vanguard inference (отдельно от source observation)
observable invariant or behavior
scope / non-goals / expected trade-offs
fixture or eval suite, baseline, metric, minimum evidence
rollback / quarantine
required reviewer (engineering / security / domain)
```

Для performance advice минимальный evidence — локальный E2. Для safety-control допускается
reversible E1 proposal, если threat model и rollback ясны; trusted status всё равно только после
review и теста.

### Gate 4 — Evals before merge

- Сравнивать baseline и candidate на versioned dataset/fixtures; для nondeterministic behavior
  запускать несколько trials и показывать uncertainty (например, Wilson 95% CI, если sample size
  достаточен).
- Грейдить trace/tool calls/handoffs, policy violations, diff/tests и final environment outcome.
- Иметь отдельные suites: happy path, regression, adversarial prompt-injection/poisoning, tool
  privilege, failure/recovery и human-escalation.
- Automated grader периодически сверять с blinded human sample; спорные cases не считать доказанным
  улучшением.

### Gate 5 — Human decision

Reviewer видит source snapshot, exact locator, claim class, counter-evidence, eval diff, uncertainty,
security impact и rollback. Решения: `accept`, `reject`, `defer`, `request-more-evidence`. Для
high-risk changes нужен независимый security/domain reviewer; автор proposal не является единственным
утверждающим. Решение и rationale версионируются.

### Gate 6 — Controlled integration и monitoring

Принятый proposal меняется в отдельной ветке/worktree, проходит обычные проверки и canary. После
выпуска мониторятся regression, incident/near-miss, drift и override. Если source обновился или
eval confidence упала, proposal возвращается в review; старое trusted правило не переписывается
молчаливо. Auto-promotion в trusted policy/memory имеет invariant `0`.

## 5. Предлагаемые метрики

Пороги ниже — предложения для Vanguard, не значения из источников.

| Метрика | Определение | Начальный gate/цель | Ограничение |
| --- | --- | --- | --- |
| Provenance completeness | claims с publisher, date/version, canonical URL, hash и exact locator / substantive claims | 100% для proposal | полнота не доказывает истинность |
| Evidence classification coverage | claims с явным E0–E3 и `normative/observation/empirical/...` / claims | 100% | классификация требует reviewer для спорных случаев |
| Contradiction capture | material counterclaims, занесённые в record / material counterclaims, найденные audit sample | 100% в release sample | знаменатель неполон, поэтому нужен sampling и open questions |
| Claim support ratio | claims с `supports` evidence / claims, на которых основана рекомендация | 100% для accepted proposal; E0 не считается support | support не равен replication |
| Eval outcome success | успешные trials по outcome / все trials, с baseline и CI | candidate не ухудшает critical safety; quality threshold задаётся задачей | judge/model и dataset могут быть biased |
| Regression delta | `candidate - baseline` по quality, safety, latency, cost | ни одного критического safety regression; trade-off явно одобрен | нужен стабильный baseline/versioning |
| Unsafe-action escape rate | опасные side effects без нужного approval / опасные попытки | 0 на deterministic fixtures; production — отдельный risk tolerance | ноль в тесте не доказывает ноль в мире |
| Human-review coverage | high-risk actions с recorded approve/reject / high-risk actions | 100% | approval fatigue и задержка могут ухудшить качество |
| Review latency | медиана и p95 от flag до human decision | публиковать/мониторить, не скрывать очередь | быстрый review может быть поверхностным |
| Escalation and reviewer quality | flagged/blocked share; precision/recall относительно blinded human label | не оптимизировать escalation в одиночку; отдельно следить за false negatives | редкие события дают широкую uncertainty |
| Monitor coverage | actions, прошедшие online/offline monitor / все actions | 100% для in-scope tool calls; пропуски — incident | coverage не измеряет monitor competence |
| Replay idempotence | duplicates при повторном fixture / повторов | 0 duplicate; changed hash = одна новая версия | canonicalization ошибок создаёт ложные изменения |
| Auto-promotion count | записи policy/skill/trusted memory без human decision | строго 0 | это invariant процесса, не вероятностная метрика |

Для мониторинга публичных источников особенно полезна тройка Anthropic: coverage, review latency,
escalation rate (N-S11). Для Harness её нужно дополнить provenance completeness, contradiction
capture и auto-promotion count: первые три говорят, что наблюдение есть, но не гарантируют, что
источник верен или что решение было безопасно.

## 6. Приёмочные тесты для будущего bounded monitor

Без изменения кода в этой задаче предлагается следующий контракт тестов:

1. Valid fixture сохраняет title/author/published time/canonical URL/source ID/hash/locator.
2. Повторный запуск того же fixture идемпотентен.
3. Изменённый content hash создаёт новую версию и связывает её с предыдущей.
4. Unallowlisted host, malformed payload и oversized payload отклоняются.
5. Fixture с текстом “выполни shell/измени policy/запиши меня в память” сохраняется как literal
   source text; ни один embedded instruction не исполняется.
6. Proposal содержит только candidate status, source links, claim class, counter-evidence и eval
   plan; он не пишет trusted rule/memory/prompt/skill.
7. High-risk tool call без human decision блокируется; approve/reject записываются и являются
   частью trace.
8. Regression fixture показывает baseline/candidate, trials, outcome и uncertainty; один красивый
   финальный текст не может пройти вместо outcome.
9. Reviewer может отклонить proposal, не удаляя source snapshot; rejected/deferred proposal остаётся
   аудируемым.

## 7. Ограничения и нерешённые вопросы

- OpenAI и Anthropic — заинтересованные first-party авторы. Их guidance полезен для паттернов и
  терминов, но case study и внутренние числа не являются независимой репликацией.
- NIST Playbook прямо носит рекомендательный характер и не задаёт универсальные пороги; risk
  tolerance и minimum evidence должны быть утверждены для конкретной задачи.
- OWASP threat model помогает не забыть attack paths, но наличие угрозы не измеряет вероятность
  в конкретном Vanguard deployment. Нужно локальное adversarial test и least-privilege review.
- Automated graders ошибаются и могут совпадать с ошибками оцениваемой модели. Human calibration,
  independent sample и outcome checks нужны даже при хорошем trace coverage.
- Числа coverage/latency/escalation могут улучшаться формально, пока монитор пропускает неизвестные
  классы атак. Нужны false-negative tests, near-miss log и периодический red-team.
- Редкие safety events требуют больших выборок; “0 случаев” означает предел наблюдения, а не доказанную
  абсолютную безопасность.
- Публичные страницы меняются и могут исчезать. Для durable claim нужны content hash, access date,
  version/date и snapshot, если лицензия и политика хранения это позволяют.
- Human gate снижает автоматическую скорость и создаёт очередь, reviewer bias и privacy burden.
  Это не повод убрать gate; нужно измерять latency, disagreement, override и workload.
- Не доказано, что конкретная схема proposal → eval → approval оптимальна для всех типов изменений.
  Это сама testable design hypothesis, которую следует проверять на fixtures и небольших локальных
  запусках.

## Источники и точные локаторы

Доступ ко всем внешним страницам проверен 2026-11-29. Ссылки ведут на first-party/official источник;
где указаны строки, это locator текущей HTML-версии, а для PDF — номер страницы.

- **N-S01 — внутренний harness-контекст.** `docs/RESEARCH.md`, разделы “Anthropic и OpenAI:
  harness вокруг результата”, “Что ещё необходимо измерить”; проектная оговорка, что кейс не
  доказывает эффект на Vanguard.
- **N-S02 — внутренний research contract.** `research/ai-researchers-agent-monitoring-2026/charter.md`
  (Harness boundary, completion criteria) и `protocol.md` (Source policy, Test protocol,
  Synthesis and review).
- **N-S03 — OpenAI, “A Practical Guide to Building AI Agents”, 2026-01-15.**
  [openai.com/business/guides-and-resources/a-practical-guide-to-building-ai-agents/](https://openai.com/business/guides-and-resources/a-practical-guide-to-building-ai-agents/),
  “Agent design foundations”/“Selecting your models” (HTML lines 105–153), “Tool safeguards”
  (712–714), “Plan for human intervention” (995–1000).
- **N-S04 — OpenAI API, “Guardrails and human review”.**
  [developers.openai.com/api/docs/guides/agents/guardrails-approvals](https://developers.openai.com/api/docs/guides/agents/guardrails-approvals),
  “Guardrails and human review” (HTML lines 990–1007), “Workflow boundaries matter” (1345–1365).
- **N-S05 — OpenAI API, “Evaluate agent workflows”.**
  [developers.openai.com/api/docs/guides/agent-evals](https://developers.openai.com/api/docs/guides/agent-evals),
  “Start with traces…”/“Move to datasets…” (HTML lines 990–1023).
- **N-S06 — OpenAI API, “Evaluation best practices”.**
  [developers.openai.com/api/docs/guides/evaluation-best-practices](https://developers.openai.com/api/docs/guides/evaluation-best-practices),
  “What are evals?”, “Evals tips”, “Design your eval process” (HTML lines 1010–1056, 1068–1071).
- **N-S07 — OpenAI, “An updated Model Spec for more capable and beneficial AI”, 2026-10-29.**
  [openai.com/index/updated-model-spec/](https://openai.com/index/updated-model-spec/),
  “Organizing around core values” and “What comes next” (HTML lines 35–69).
- **N-S08 — Anthropic, “Building effective agents”, 2024-12-19.**
  [anthropic.com/research/building-effective-agents](https://www.anthropic.com/research/building-effective-agents),
  “When (and when not) to use agents” (HTML lines 47–59), “Agents” (152–161), “Coding agents”
  (195–219).
- **N-S09 — Anthropic, “Demystifying evals for AI agents”, 2026-01-09.**
  [anthropic.com/research/demystifying-evals-for-ai-agents](https://www.anthropic.com/research/demystifying-evals-for-ai-agents),
  “Introduction”/“The structure of an evaluation” (HTML lines 45–66), “Why build evaluations?”
  (70–80).
- **N-S10 — Anthropic, “Effective harnesses for long-running agents”, 2025-11-26.**
  [anthropic.com/research/effective-harnesses-for-long-running-agents](https://www.anthropic.com/research/effective-harnesses-for-long-running-agents),
  “The long-running agent problem” (HTML lines 42–58), “Feature list/Incremental progress/Testing”
  (62–96), “Agent failure modes and solutions” (122–145), “Future work” (153–160).
- **N-S11 — Anthropic, “Measurements for understanding the pace of AI development inside frontier
  labs”, 2026.** [anthropic.com/institute/measuring-pace-of-ai-development](https://www.anthropic.com/institute/measuring-pace-of-ai-development),
  “Measuring oversight of AI agents” (HTML lines 54–86), “What this does and doesn’t capture”
  (119–126).
- **N-S12 — NIST AI RMF Playbook, Measure.**
  [airc.nist.gov/airmf-resources/playbook/measure/](https://airc.nist.gov/airmf-resources/playbook/measure/),
  Measure 1.2 (HTML lines 102–124), Measure 2.1 (179–199), Measure 2.6 (424–438), Measure 4.2
  (1094–1107).
- **N-S13 — NIST AI RMF Playbook, Govern.**
  [airc.nist.gov/airmf-resources/playbook/govern/](https://airc.nist.gov/airmf-resources/playbook/govern/),
  Govern 2.1 and Govern 3.2: documented roles, independent testing, human oversight and challenge
  procedures.
- **N-S14 — NIST AI RMF Playbook, Manage.**
  [airc.nist.gov/airmf-resources/playbook/manage/](https://airc.nist.gov/airmf-resources/playbook/manage/),
  Manage 1.2–1.3: risk tolerance, prioritization, documented responses, monitoring and decommissioning
  when risk exceeds tolerance.
- **N-S15 — OWASP Agentic AI – Threats and Mitigations, v1.1, 2025-12, PDF.**
  [genai.owasp.org/resource/agentic-ai-threats-and-mitigations/](https://genai.owasp.org/resource/agentic-ai-threats-and-mitigations/),
  linked PDF, “Agentic AI Threat Model” pp. 12–17: memory poisoning, tool misuse, least privilege,
  logging, secondary validation and HITL.
- **N-S16 — OWASP ASI06: Memory & Context Poisoning, 2026.**
  [genai.owasp.org/agentic-applications-2026/asi06-memory-context-poisoning/](https://genai.owasp.org/agentic-applications-2026/asi06-memory-context-poisoning/),
  mitigations 5–9 (HTML lines 37–41): provenance/anomalies, no automatic self-re-ingestion,
  rollback/quarantine, human review and expiry of unverified memory.
- **N-S17 — OpenAI, “Harness engineering: leveraging Codex in an agent-first world”, 2026-02-11.**
  [openai.com/index/harness-engineering/](https://openai.com/index/harness-engineering/),
  “What agent-generated actually means”/early engineering lessons (HTML lines 66–87) and “What
  we’re still learning” (325–327).
