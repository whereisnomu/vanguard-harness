# Reliability and operations: beyond a basic agent harness

Дата заметки: **2026-11-29**. Дата проверки веб-источников: **2026-11-29**. Локальные идентификаторы `R-01`–`R-10` относятся только к этой заметке; общие `sources.jsonl`, `claims.jsonl`, `charter.md`, `protocol.md` и `synthesis.md` намеренно не изменялись.

## Короткий вывод

Обычный harness сохраняет контекст и checkpoint, но надёжная AI-разработка требует ещё пяти
механизмов: (1) явной машины состояний с различением `completed`, `failed` и `unknown`; (2)
идемпотентных внешних эффектов и reconciliation перед повтором; (3) трассировки результата к
входам, версии модели/инструмента, человеку и плану; (4) SLO/incident loop с измеримыми TTD/TTR;
(5) проверяемого backup/restore и человеческого gate для рискованных переходов. Durable execution
полезен как модель, но checkpoint не делает внешний side effect exactly-once.

Рекомендуемый порядок для Vanguard: сначала контроллер, event/evidence contract, idempotency keys
и read-back reconciliation; затем OTel-совместимые traces, SLO и restore drill; только после
измеренного спроса — внешний постоянно работающий durable runtime. В 2027 не следует считать
переход к Temporal или «полной автономии» обязательным следствием этих источников.

## Реестр первичных/официальных источников

### R-01 — Temporal: durable execution

- URL: https://docs.temporal.io/durable-execution
- Название: *What is Durable Execution?*
- Издатель: Temporal Technologies, Inc.
- Дата/версия: текущая документация; внизу страницы copyright 2026; отдельная дата ревизии не указана; доступ 2026-11-29.
- Точный locator: `How Temporal preserves progress`, строки 79–94; `Permanent failures`, строки 105–113.
- Observation: Event History сохраняет запланированные Activities и их результаты, timers и messages; после остановки Worker другой Worker replay-ит историю, восстанавливает состояние и не запускает уже завершённые шаги снова. Временные сбои retry-ятся, постоянные требуют вмешательства, а отрицательный бизнес-результат не равен ошибке.
- Transfer limit: это семантика Temporal Workflow, не доказательство того, что текущему harness нужен Temporal Service.

### R-02 — Temporal: activities, retries и idempotency

- URL: https://docs.temporal.io/activities
- Название: *What is a Temporal Activity?*
- Издатель: Temporal Technologies, Inc.
- Дата/версия: текущая документация; copyright 2026; отдельная дата ревизии не указана; доступ 2026-11-29.
- Точный locator: `What is a Temporal Activity?`, строки 72–91.
- Observation: Activity — отдельное действие, которое может быть недетерминированным; Temporal рекомендует делать его idempotent, потому что retry может повторить side effect. Большие действия лучше дробить; heartbeat details могут переносить checkpoint между попытками.
- Transfer limit: рекомендация переносится на адаптеры эффектов Vanguard, но не означает, что запись в Git или файл сама по себе идемпотентна.

### R-03 — OpenTelemetry GenAI semantic conventions

- URL: https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/execute-tool.md
- Название: *Semantic Conventions for Generative AI — Execute Tool*
- Издатель: OpenTelemetry / CNCF community.
- Дата/версия: ветка `main`, conventions имеют статус `Development`; README репозитория не объявляет numbered release; доступ 2026-11-29. Это нужно pin-ить commit-ом при внедрении.
- Точный locator: `Span name SHOULD be ...`, строки 526–561; раздел command execution, строки 640–689.
- Observation: для `execute_tool` нужны низкокардинальные идентификаторы операции и инструмента; `error.type` и `gen_ai.agent.name` записываются при применимости; аргументы и результат вызова помечены `Opt-In`, то есть не должны попадать в telemetry без явного решения о чувствительности.
- Transfer limit: conventions описывают форму сигналов, а не SLO и не полноту конкретной instrumentation library; Development-статус означает риск несовместимых изменений.

### R-04 — W3C provenance model

- URL: https://www.w3.org/TR/2013/REC-prov-dm-20130430/
- Название: *PROV-DM: The PROV Data Model*
- Издатель: W3C.
- Дата/версия: W3C Recommendation, 2013-04-30; latest published version указана на странице; доступ 2026-11-29.
- Точный locator: abstract, строки 34–35; §2.1 и таблица отношений, строки 530–549; §5.2.1 `Derivation`, строки 857–862; §5.3.3 `Association`, строки 999–1017.
- Observation: provenance связывает entities, activities и agents; `used`, `wasGeneratedBy`, `wasDerivedFrom` и `wasAssociatedWith` позволяют выразить происхождение результата, ответственного агента и план. Явная цепочка usage/activity/generation предназначена для анализа provenance и воспроизводимости.
- Transfer limit: PROV-DM — модель отношений, а не готовая схема Vanguard; поля, retention и trust policy нужно выбрать локально.

### R-05 — SQLite online backup

- URL: https://sqlite.org/backup.html
- Название: *SQLite Backup API*
- Издатель: SQLite Consortium.
- Дата/версия: текущая официальная документация SQLite; номер версии/дата страницы не указаны; доступ 2026-11-29.
- Точный locator: §1 `Using the SQLite Online Backup API`, строки 39–55; §1.1, строки 56–62.
- Observation: простое копирование живого `.db` может дать повреждённую резервную копию при сбое питания; Online Backup API позволяет инкрементальную копию при коротких чтениях блокировок и создаёт snapshot, побитово идентичный состоянию источника на начало копирования.
- Transfer limit: API обеспечивает snapshot базы, но не резервирует автоматически Git metadata, worktrees, run logs или конфигурацию; restore нужно проверять отдельно.

### R-06 — Git linked worktrees

- URL: https://git-scm.com/docs/git-worktree
- Название: *git-worktree — Manage multiple working trees*
- Издатель: Git project.
- Дата/версия: manual показывает latest version `2.56.0`; доступ 2026-11-29.
- Точный locator: `DESCRIPTION`, строки 241–262; `git worktree prune/remove/repair`, строки 246–254 и 263; `DETAILS` про `$GIT_DIR/worktrees`, строки 426–427.
- Observation: linked worktree разделяет рабочую копию с репозиторием, но имеет административные metadata в основном Git directory; удалённую без `git worktree remove` копию позднее можно prune-ить или repair-ить.
- Transfer limit: worktree — механизм Git-изоляции места интеграции, не OS sandbox и не backup boundary; резервная копия должна включать main repository и соответствующие administrative files.

### R-07 — SLO и incident response

- URL: https://sre.google/static/pdf/Anatomy_Of_An_Incident.pdf
- Название: *Anatomy of an Incident: Google’s Approach to Incident Management for Production Services*
- Издатель: Google SRE; книга опубликована O’Reilly Media.
- Дата/версия: first edition, 2022-01-24; PDF copyright 2022; доступ 2026-11-29.
- Точный locator: Chapter 4 `Mitigation and Recovery`, PDF pp. 26–28, строки 971–1056; определения SLI/SLO и user journey — строки 984–1018; Chapter 5 `Postmortems and Beyond`, строки 1561–1563 и 1635–1638.
- Observation: SLI измеряет пользовательский результат, SLO задаёт target на период; incident lifecycle разделён на preparedness, response и recovery. TTD, TTR и time between failures — отдельные operational metrics; postmortem action items должны попадать в обычный backlog.
- Transfer limit: это опубликованный опыт Google, а не универсальные пороги для локального desktop harness; human response delay из отчёта не следует превращать в постоянный закон.

### R-08 — NIST human oversight, provenance и incident review

- URL: https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf
- Название: *Artificial Intelligence Risk Management Framework: Generative Artificial Intelligence Profile*
- Издатель: National Institute of Standards and Technology (NIST), report AI 600-1.
- Дата/версия: опубликован 2024-07-26; страница NIST указывает update 2026-04-08; доступ 2026-11-29.
- Точный locator: `A.1.2 Organizational Governance`, PDF p. 7; `GV-1.5-001..003`, PDF p. 15; `GV-1.6-003`, PDF p. 16; `MS-2.5-003..006`, PDF p. 31; `MP-5.1-005`, PDF p. 27.
- Observation: разные human-AI configurations требуют разного уровня oversight; NIST предлагает дополнительный review, tracking и documentation для GAI, хранение истории TEVV, after-action review incident response, inventory с provenance/oversight roles/model versions и проверку источников/citations.
- Transfer limit: это voluntary risk-management profile, не обязательный production control и не готовая классификация риска для Vanguard.

### R-09 — OpenAI agent-engineering case study

- URL: https://openai.com/index/harness-engineering/
- Название: *Harness engineering: leveraging Codex in an agent-first world*
- Издатель: OpenAI; автор Ryan Lopopolo.
- Дата/версия: 2026-02-11; доступ 2026-11-29.
- Точный locator: `Increasing application legibility`; `We made repository knowledge the system of record`; `Enforcing architecture and taste`; `Increasing levels of autonomy`; `What we’re still learning`.
- Observation: в кейсе agent-readable repository artifacts, worktree-local app/logs/metrics/traces, structural tests и custom linters делают правила механически проверяемыми; люди остаются на уровне приоритизации и judgment, а агент эскалирует, когда judgement необходим.
- Transfer limit: это vendor case study про внутренний продукт и собственный Codex workflow; заявленные throughput/time results не являются независимым benchmark-ом Vanguard.

### R-10 — Anthropic long-running-agent case study

- URL: https://www.anthropic.com/research/effective-harnesses-for-long-running-agents
- Название: *Effective harnesses for long-running agents*
- Издатель: Anthropic, Engineering.
- Дата/версия: опубликовано 2025-11-26; доступ 2026-11-29.
- Точный locator: `The long-running agent problem`; `Future work`; таблица `Agent failure modes and solutions`, строки 122–152.
- Observation: многооконный coding workflow использует initializer, progress file и начальный Git commit; каждая последующая сессия выбирает малый инкремент, читает progress/log и Git history, проверяет состояние приложения и оставляет commit/update. Названы failure modes: попытка сделать слишком много, undocumented progress, premature victory и лишнее время на запуск среды.
- Transfer limit: это демонстрация одного harness для full-stack web app; она показывает полезные recovery artifacts, но не доказывает универсальный multi-agent design.

## Observation → inference → 2027 scenario

### Evidence-grounded observations

1. Event history и replay восстанавливают управляющее состояние, но внешний вызов может быть повторён; Temporal поэтому выносит недетерминированное действие в Activity и рекомендует idempotency (R-01, R-02).
2. Трассировка должна различать workflow/agent/tool execution и не записывать аргументы/результаты без opt-in; иначе надёжность и приватность конфликтуют (R-03).
3. Provenance должна показывать не только `source URL`, но и цепочку `used → activity → generated`, ответственного agent/role и plan (R-04).
4. Живой state нельзя считать сохранённым по факту копирования файла; SQLite прямо отделяет безопасный online snapshot от наивной копии (R-05). Git worktree добавляет отдельный слой metadata (R-06).
5. Операционное качество — это пользовательские SLI/SLO, время обнаружения/смягчения и follow-up после инцидента, а не только exit code worker-а (R-07).
6. Human approval должен быть риск-тированным и проверяемым артефактом; «агент работал автономно» не отменяет ownership и incident review (R-08, R-09).
7. Межоконный handoff должен быть частью продукта: progress, маленький следующий шаг, чистая рабочая копия и self-verification (R-10).

### 2027 scenario (сценарии, не прогнозы)

- **S1 — durable runtime становится оправданным только при операционном пороге.** Если к 2027
  появятся многодневные ожидания сигналов, несколько worker-машин, частые restarts и измеримый
  backlog ручного resume, внешний durable runtime может снизить стоимость восстановления. Leading
  indicators: queue age, доля `unknown`, ручные часы на reconciliation, cross-machine recovery rate.
  Подготовка обратима: держать controller/effect-adapter contract и экспорт event history, не
  связывая модель домена с Temporal API.
- **S2 — GenAI tracing стабилизируется, но schema churn сохранится.** Если OTel conventions выйдут
  из Development и появятся pinned schema releases у нужных SDK, можно включить больше автоматических
  dashboards. До этого нужен один локальный adapter, pin commit и redaction policy; при breaking
  change выключается экспортный adapter, а не сам workflow.
- **S3 — human-in-the-loop сместится к исключениям, но не исчезнет.** Рост доли низкорисковых
  задач с автоматическим acceptance может сократить approvals, однако provenance, destructive
  effects, policy changes и incident recovery останутся human-owned. Leading indicators: approval
  latency, bypass attempts, post-merge defects и доля решений, которые пришлось эскалировать после
  автоматического acceptance. Rollback — повысить risk tier и вернуть обязательный gate.

### Engineering inference: lifecycle baseline сверх обычного harness

Минимальная baseline-модель для Vanguard должна выглядеть так:

```text
intake → prepare → execute → checkpoint → verify → human gate → integrate/release
                  ↘ retry/reconcile ↗                 ↘ incident → rollback/restore
```

Для каждого `run_id/task_id` контроллер обязан хранить:

- **Intake:** spec/input hashes, risk tier, owner, allowed paths/tools, time/cost budget, target SLO и rollback target.
- **Prepare:** pinned versions (harness, skill, model/provider, tool schema), clean worktree, provenance root, pre-run backup/checkpoint и correlation IDs.
- **Execute:** отдельные операции с `operation_id` и idempotency key; классификация `transient`, `permanent`, `negative-result`, `unknown`; bounded retry/backoff; side effects только через effect adapter.
- **Checkpoint/replay:** append-only event с monotonic sequence, before/after hash, input/output references и cursor; replay восстанавливает controller state, а не повторяет side effect вслепую.
- **Verify:** tests/evals, diff/evidence review, trace completeness, provenance links; `completed` недействителен без наблюдаемого evidence.
- **Human gate:** exact target/diff, reason, risk, expiry and approver identity; timeout или отказ переводит run в `paused`, не в silent retry.
- **Integrate/release:** внешний controller повторно проверяет worker result, Git OID, worktree ownership, acceptance gates и создаёт точку возврата.
- **Operate:** SLI/SLO, retry amplification, queue age, TTD/TTR, error-budget burn, escalation; incident state и postmortem links.
- **Backup/restore:** snapshot research/run artifacts, SQLite through Online Backup API, Git repository plus worktree metadata; restore в новый каталог с проверкой hashes и повторным чтением state.
- **Retire/GC:** retention policy, export без секретов, verified archive; prune worktree только после завершения/backup и отсутствия незавершённого task.

Это inference, а не готовое требование источников. Оно расширяет текущую модель Vanguard (state,
events, checkpoints, worktrees, evidence) именно там, где нужны внешние эффекты, операционные
бюджеты и восстановление данных.

### Failure modes and enforcement points

| Failure mode | Что наблюдаем | Enforcement point | Реакция/rollback |
|---|---|---|---|
| Worker умер после external write, до ack | outcome `unknown`, возможен duplicate | effect adapter: idempotency key + read-back/reconciliation | pause operation; сверить внешний state; продолжить только после `confirmed` |
| Retry storm или provider rate limit | рост attempts, queue age, error-budget burn | controller retry policy: exponential bounded backoff, max duration, non-retryable classes, circuit break | disable affected operation; manual resume после исправления |
| Checkpoint есть, artifact отсутствует/повреждён | hash mismatch или gap sequence | atomic checkpoint writer + post-write fsync/hash/read-back | restore previous checkpoint; не объявлять task completed |
| Replay не детерминирован из-за времени/LLM/tool | diverging event or output hash | deterministic controller; model/tool calls as recorded activities; replay gate | start new attempt from last valid checkpoint, сохранив старую историю |
| Duplicate/late event или повторный controller | sequence collision, double merge/commit | unique `(run_id, operation_id, attempt)` and idempotent reducer | reject duplicate; reconcile state before accepting next event |
| Недоверенный источник меняет план | prompt injection, source instruction in evidence | read-only ingestion boundary, source trust label, no execute from retrieved text | quarantine source/evidence; human review; no memory promotion |
| Trace leaks prompt/tool arguments or explodes cardinality | secret in telemetry, high-cardinality labels | OTel adapter: redaction, opt-in payloads, low-cardinality names, retention | drop/scrub export; rotate exposed secret; keep event hash only |
| SLO alert is noisy или reviewer недоступен | alert fatigue, approval timeout | burn-rate alert + escalation timer + explicit human gate state | pause high-risk work; continue only low-risk read-only tasks |
| Restore неполный | missing SQLite snapshot, `.git/worktrees`, state or hashes | backup manifest + clean-directory restore drill | stop rollout; use last known-good snapshot; do not delete failed backup |
| Agent declares victory prematurely | feature/evidence gap, dirty worktree, no verification | session-start health check and session-end clean-state gate | reopen task, revert only through controller-owned recovery, preserve evidence |

## Pilot scorecard

Пороговые значения ниже — **предлагаемые acceptance criteria для пилота**, а не факты из источников.
Сначала снять baseline на 20–30 одинаковых задачах legacy/Vanguard; затем повторить с reliability
mode. Не менять runtime в рамках этой заметки.

| Dimension | Metric | Pilot target / evidence |
|---|---|---|
| Recovery | completion after kill/restart from checkpoint | ≥95% задач продолжаются без ручного переписывания state; 100% recovery tests имеют event/evidence trail |
| Side effects | duplicate external effects per 100 operations | 0 подтверждённых duplicate; 100% `unknown` получают reconciliation или explicit human disposition |
| Replay | deterministic replay divergence | 0 unexplained divergence на fixture; каждый replay имеет before/after hashes |
| Retry | retry amplification and boundedness | p95 attempts ≤2 для transient fixture; ни одна попытка не превышает declared time/attempt budget |
| Operations | TTD/TTR и SLO | TTD/TTR вычисляются из event timestamps; ≥95% пилотных runs укладываются в declared completion SLO |
| Trace quality | correlation/completeness | ≥99% tool effects имеют `run_id`, `task_id`, `operation_id`, status и evidence pointer; payloads остаются redacted by default |
| Human control | approval correctness | 100% high-risk effects имеют target/diff/approver/decision; 0 bypass через retry или replay |
| Restore | RPO/RTO and integrity | 3 успешных restore drills в чистый каталог; state, SQLite snapshot, Git OID и worktree manifest совпадают; RPO не хуже последнего checkpoint |
| Cost/latency | accepted-result cost and p95 duration | сравнить cost per accepted task, tokens/attempt и p95 duration с baseline; rollback при регрессии >20% без качества-компенсации |
| Quality | accepted task and rework | acceptance rate, human correction count, post-merge defects и reopened tasks не хуже baseline |

## Rollout and rollback

1. **Shadow:** только записывать correlation IDs, event hashes и redacted traces; не менять retry или
   side effects. Проверить cardinality, leakage и стоимость.
2. **Single adapter:** включить idempotency/reconciliation для одного обратимого эффекта и kill/restart
   fixture. Human gate оставить обязательным.
3. **State/SLO:** включить explicit `unknown`, bounded retries, burn-rate alerts, backup manifest и
   restore drill. Не добавлять новый durable service, пока локальные метрики не подтверждают узкое место.
4. **Expansion:** распространить на остальные адаптеры после acceptance; pin OTel convention commit,
   schema и retention. Отдельно принять human approval policy.

Rollback должен быть флагом контроллера, а не изменением истории: остановить новые high-risk runs,
дать завершиться или вручную reconciliate in-flight operations, отключить новый adapter/retry policy,
перейти на manual `pause/resume` и last-known-good checkpoint, затем подтвердить Git/SQLite/evidence
integrity. Триггеры немедленного возврата: duplicate effect, bypass human gate, failed restore drill,
secret leakage, необъяснимый replay divergence или >20% regression p95/cost без выигрыша в accepted
quality. Логи, event history и failed backup сохраняются для incident review; удаление следов не является
rollback.

## Короткий handoff

Следующему исполнителю: прочитать эту заметку вместе с `charter.md` и `protocol.md`; не считать
локальные `R-*` заменой shared ledgers. Следующий полезный шаг — сопоставить baseline с фактическими
границами `runner.py`, `sessions.py`, `memory.py` и `git/worktree` controller, затем написать отдельный
обратимый pilot plan с владельцами файлов и fixtures для `unknown outcome`, duplicate event,
kill/restart и restore. Открытые вопросы: какие реальные внешние эффекты допускаются в scope, где
лежит canonical backup, какой OTel exporter разрешён и какие действия требуют обязательного человека.

