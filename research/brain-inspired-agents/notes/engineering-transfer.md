# Перенос brain-inspired механизмов в Vanguard

Дата исследования: 2026-11-28. Область: hippocampal/replay memory networks, continual
learning, catastrophic forgetting, hierarchical planning, predictive processing/world models,
active information gathering, metacognitive stopping, working memory и long-running harnesses.

Это инженерный transfer note, а не утверждение, что мозг «реализует алгоритм X». Нейробиологическое
наблюдение принимается в проект только тогда, когда для него есть программная абстракция,
измеримая гипотеза, baseline и безопасный rollback. Нейрохимические термины используются как
названия функций управления (например, novelty-sensitive gain), а не как буквальные software
переменные «дофамин» или «норадреналин».

## Краткий вывод

Лучший перенос для Vanguard — не обучение параметров модели и не симуляция мозга, а
двухконтурная память с replay и строгим контролем переходов:

```text
наблюдаемый task episode
  -> evidence-bearing episodic trace
  -> offline replay по novelty/failure/uncertainty/recency
  -> маленькая versioned semantic lesson с applicability и evidence
  -> human review
  -> project-scoped memory hint

текущий state + uncertainty
  -> bounded information-gain action
  -> prediction/error check
  -> typed continue | stop_success | pause_review | pause_ambiguous
  -> обычный кодовый side-effect gate
```

Приоритет внедрения:

1. **P0 — working-set и evidence schema.** Формализовать небольшой durable working set для
   каждого task/checkpoint и отличать observation, hypothesis, decision, blocker и next action.
2. **P1 — replay/consolidation без изменения весов LLM.** Повторно разбирать только выбранные
   episodes; сжимать их в версии уроков, не добавляя сырые трассы в prompt и не продвигая урок
   автоматически.
3. **P1 — stop/abstain gate.** Модель может предложить состояние, но `stop_success` разрешается
   только после проверок текущей ревизии, scope, postconditions и evidence; неопределённый
   результат переводит run в pause/reconciliation.
4. **P2 — value-of-information для инструментов.** Выбирать следующий read/check/clarifying
   action по ожидаемому снижению неопределённости, стоимости и риску; оставить hard allowlists
   и approval gates вне модели.
5. **P2 — prediction-error telemetry.** Сохранять прогноз следующего наблюдаемого результата и
   расхождение с фактом для recovery, диагностики и оценки калибровки. Полный learned world model
   пока не нужен.

В текущем Vanguard уже есть большая часть безопасного каркаса: task-scoped checkpoints и
`journal.jsonl`, `inflight` reconciliation, `context_rollover`, bounded handoff, DAG с
`depends_on`, isolated worktrees, Git/evidence snapshots, project-scoped SQLite memory и
review-only learning proposals. Поэтому следующая ценность — не новый orchestrator, а более
качественная селекция и консолидация наблюдений поверх этих границ.

## Что уже существует в Vanguard

| Функция | Наблюдаемая реализация | Что закрыто | Чего не хватает для brain-inspired transfer |
|---|---|---|---|
| Рабочая память task | `src/vanguard/sessions.py`: `messages`, `notes`, `files`, `pending`, `inflight`, `generation`, `window`, `CHECKPOINT.md` | Ограниченное окно, смена контекста, сохранение решения и следующего шага | Явные типы working-set entries, приоритет, freshness и конфликтующие гипотезы |
| Replay/восстановление | `Session.recover`, `journal`, `windows/`, `resume` | Идемпотентное продолжение известных file writes и остановка на неизвестном `run_check` | Offline replay эпизодов для улучшения политики; сейчас журнал в основном audit/recovery |
| Планирование | `src/vanguard/runner.py` и контракт плана: небольшие tasks, зависимости, checks, integration | Иерархия run → task, serial integration, blocked dependencies | Явный subgoal contract: precondition, invariant, termination и postcondition |
| Эпизодическая/проверенная память | `src/vanguard/memory.py`: SQLite facts, project key, обязательный evidence pointer, bounded content | Проектная изоляция и отсутствие evidence-less facts | Typed trace/lesson, applicability, validity/expiry, supersedes/conflict и retrieval score |
| Continual learning | `src/vanguard/learning.py`: повтор сигнала в двух runs → proposal → human approve/reject → memory | Нет автоматического изменения trusted rules/skills/code | Replay buffer, novelty/salience policy, regression audit и измерение forgetting |
| Predictive/error checks | preflight, acceptance checks, Git snapshots, `checks_current` | Фактически проверяется текущая ревизия; stale checks не принимаются | Машинная запись прогноза, observed outcome и calibrated error |
| Information gathering | worker tools: read/list/check, `modern_web_guidance`, scoped terminal/browser routes | Инструментные права и scope в коде | Решение «какой следующий read/check даст максимальный value-of-information» |
| Metacognitive stop | worker завершает после текущих checks; `WorkPaused`, `UncertainAction`, `stagnant_sessions` | Уже есть pause при неизвестном исходе/стагнации | Typed abstain/stop reason и измерение premature stop/overrun |
| Долгие runs | `.vanguard/runs/<id>/`, state/events/evidence, bounded context sessions | Durable handoff и crash recovery | Offline consolidation phase и task-level memory budget |

**Следствие:** самые дешёвые и проверяемые улучшения находятся в `sessions.py`, `memory.py`,
`learning.py`, evidence schema и evaluation fixtures. Изменение модели, нейроморфное железо,
vector DB и новый scheduler не являются необходимыми первыми шагами.

## 1. Hippocampal replay, episodic memory и consolidation

### Наблюдение

Обзор hippocampal replay описывает повторное воспроизведение траекторий в состоянии покоя и во
время задачи; предполагаемые функции включают consolidation, recall, spatial working memory,
planning и reinforcement learning, причём роль replay меняется в зависимости от task demand и
arousal [S-001]. В человеческих intracranial EEG ripple-triggered replay в nREM был связан с
последующим запоминанием, тогда как общий replay сам по себе не предсказывал память [S-002,
Abstract и Results]. Это важное ограничение: «больше replay» не равно «лучше память».

Длительная реактивация после novel experience у крыс сохранялась до нескольких часов и была
слабее после familiar experience [S-003, Abstract/Discussion]. Cueing может смещать содержание
replay к выбранному опыту [S-004, Abstract/Discussion]. Переносимая инженерная идея поэтому
состоит из **selection + replay + consolidation**, а не из слепкого повторения всего журнала.

### AI evidence

- CLEAR смешивает on-policy learning на новом опыте для plasticity с off-policy learning и
  behavioral cloning из replay для stability; это уменьшило forgetting в multi-task RL без
  знания явных task boundaries [S-005, pp. 1–2, Abstract/Introduction].
- Deep Generative Replay использует generator + solver, чтобы interleave синтетические следы
  старых задач с новой задачей [S-006, Abstract]. Это доказательство полезности схемы для
  trainable models, но не доказательство, что Vanguard должен генерировать синтетический кодовый
  опыт.
- Replay и consolidation решают разные части stability-plasticity dilemma: replay сохраняет
  доступ к прошлому, а parameter regularization защищает важные параметры. EWC замедляет
  изменение весов, важных для старых задач, и показал sequential retention на classification и
  Atari [S-007, Significance/Abstract]. GEM хранит episodic examples и ограничивает обновление,
  ухудшающее прошлые задачи [S-008, Abstract].

### Transfer в Vanguard

Добавить в будущую схему memory не «весь transcript», а два типа артефакта:

```json
{
  "kind": "episode",
  "project": "project-id",
  "task": "task-id",
  "spec_hash": "...",
  "state_before": "evidence/path",
  "actions": [{"tool": "...", "purpose": "...", "result_ref": "..."}],
  "outcome": "passed|failed|paused|unknown",
  "surprise": "low|medium|high",
  "salience": ["failure", "novelty", "scope-boundary"],
  "evidence": ["run/evidence/..."],
  "created_at": "..."
}
```

и отдельно:

```json
{
  "kind": "lesson",
  "text": "...",
  "applies_when": ["..."],
  "does_not_apply_when": ["..."],
  "evidence": ["run/state.json", "run/evidence/check.json"],
  "supersedes": ["lesson-id"],
  "status": "needs-human-review|approved|rejected|stale"
}
```

Рекомендуемая replay-политика: сначала редкие failures/unknown outcomes и high-surprise
episodes; затем representative successes и episodes, где check прошёл после recovery. При
одинаковой задаче сравнивать episodes между runs, а не принимать один self-report агента.
Consolidation должна строить маленькую lesson с applicability и ссылками, разрешать конфликт
через новую версию и не удалять исходный evidence. Это переносит hippocampus→cortex semanticization
как workflow, не как утверждение о буквальной нейронной реализации.

### Измеримая гипотеза H1

На matched suite из минимум 30 повторяемых task episodes (одинаковый backend, prompt, seed,
checks и repo fixture) selective replay по `failure ∪ unknown ∪ high-surprise ∪ novelty` должен
снизить повтор одного failure kind в следующем run минимум на 20% относительно:

1. no-memory baseline;
2. replay всех эпизодов в случайном порядке.

Ограничения: не более +10% prompt tokens на задачу и не более +20% wall-clock. Отдельно измерять
`lesson_precision` (доля retrieved lessons, реально применимых к текущему task), stale advice,
conflict rate и долю episodes без evidence. Гипотеза не считается подтверждённой, если падает
severe-error rate, даже при росте task success.

## 2. Continual learning и catastrophic forgetting

### Наблюдение и AI transfer

Neuroscience-motivated EWC защищает уже выученные параметры, но даже оригинальная работа
обсуждает saturation/blackout catastrophe при исчерпании capacity [S-007, Discussion]. В
прикладном harness проблема выглядит иначе: новая lesson, stale instruction или плохая
summary может перекрыть действующую спецификацию. Это **semantic interference**, а не
parameter forgetting.

CLEAR показывает полезную разницу между stability и plasticity [S-005]. GEM формализует полезные
метрики не только accuracy, но и transfer между задачами [S-008]. Это переносимо в Vanguard как
раздельные метрики:

- **plasticity:** success/time/tool calls на новом task;
- **stability:** повторный regression suite на старых task/constraints;
- **transfer:** новый task выигрывает от approved lesson без увеличения severe errors;
- **forgetting:** старая acceptance rule перестаёт соблюдаться после новой lesson или новой
  версии skill.

### Что интегрировать

1. Разделить memory tiers: raw evidence → episodic trace → candidate lesson → approved project
   fact → trusted instruction/skill. Каждый переход требует отдельного review; самый высокий
   уровень не должен быть автоматическим.
2. Перед approve запускать replay audit: старые acceptance fixtures и known failure fixtures
   должны пройти с новой lesson, либо lesson остаётся candidate.
3. Не перезаписывать fact с тем же ключом без `supersedes`, причины, reviewer и сравнения
   evidence. Для несовместимых lessons хранить обе версии с applicability, а не выбирать по
   recency.
4. Ввести freshness/expiry для внешних фактов и версию спецификации. Memory hint всегда ниже
   current spec, как уже требует `docs/specs/self-evolving-learning.md`.

### Измеримая гипотеза H2

В сценарии из 10 последовательных изменений одного проекта (новые checks, новые backend
профили, новые failure patterns) versioned lesson + replay audit должен уменьшить rate
`old_acceptance_regression` минимум на 50% относительно текущего flat approved-memory поведения,
при этом не увеличив median retrieval/context tokens более чем на 15%. Test должен включать
намеренно конфликтующие lessons и stale source.

### Что не переносить

EWC/GEM на веса LLM не подходят текущему Vanguard: runtime не обучает backbone и не владеет
градиентами; parameter-level regularization здесь создала бы дорогостоящую иллюзию контроля.
Переносится policy stability/plasticity и replay audit, но не optimizer.

## 3. Hierarchical planning и options

### Evidence

Director показывает, что hierarchical behavior можно строить через latent goals внутри learned
world model и что это помогает на длинных sparse-reward задачах [S-009, Abstract]. DreamerV2
получает behavior в latent-space predictions отдельного world model и подчёркивает потенциал
transfer, multi-task learning и uncertainty-aware exploration [S-010, Abstract/Conclusion].

Это сильное evidence для embodied/RL domains, но не для автоматического замещения явного DAG в
software harness. У Vanguard уже есть проверяемая и более прозрачная иерархия:

```text
run objective -> task DAG -> bounded worker episode -> tool action -> acceptance check
```

### Кандидат для Vanguard

Сохранить явный DAG и добавить в task contract поля, аналогичные options:

- `preconditions`: что должно быть наблюдаемо перед запуском;
- `invariants`: что нельзя нарушить в процессе;
- `termination`: какие check/condition закрывают subgoal;
- `postconditions`: что controller проверяет после worker;
- `budget`: turns, sessions, tool calls и wall-clock;
- `replan_boundary`: только после check, pause или evidence conflict.

Это даст hierarchical decomposition без opaque latent controller. Controller выбирает next task
по dependency и evidence; worker не переписывает цель run. Adaptive re-planning разрешается лишь
на границах, иначе agent может незаметно заменить исходный objective.

### Измеримая гипотеза H3

На 20 long-horizon fixtures с одинаковым планом сравнить текущий DAG и DAG + explicit option
contract. Успех: минимум 15% меньше blocked/duplicate work и минимум 25% меньше wrong-task
edits, без роста integration conflicts и без падения acceptance success. Если улучшение есть
только на искусственных задачах, а не на реальных Vanguard runs, candidate остаётся pilot.

### Rejected

End-to-end latent task planner и MCTS для обычной разработки отклоняются на первой итерации:
дороги, трудны для audit, не имеют доказанной пользы для Git/files/checks и могут скрыть смену
цели. Они уместны как отдельный research adapter для environment, где state/action dynamics
действительно неизвестны.

## 4. Predictive processing, prediction error и world models

### Evidence и осторожность

Predictive coding — влиятельная, но не единственная интерпретация мозга; обзор evidence отмечает
разные определения и неоднородность данных [S-011, Abstract]. Поэтому переносим не тезис
«мозг минимизирует одну ошибку», а полезный инженерный цикл:

```text
predict observable outcome -> perform bounded action -> compare actual -> update state/policy
```

World-model work показывает, что latent predictive state может служить planning, но эти результаты
получены в RL environments с обучаемым model [S-010]. Для Vanguard безопаснее начать с
**symbolic predictive ledger**, не с neural simulator:

```json
{
  "action": "run_check[2]",
  "predicted": {"code": 0, "changed_paths": []},
  "observed": {"code": 1, "changed_paths": ["tests/x.py"]},
  "error": "unexpected_check_failure",
  "evidence": "..."
}
```

Кандидатные prediction targets: task status transition, changed paths, check exit code, expected
commit/OID, presence of pending external effect и expected tool result shape. Prediction не
разрешает action и не заменяет postcondition check.

### Измеримая гипотеза H4

На 30 intentionally interrupted/failed fixtures predictive ledger + reconciliation должен
снизить blind retry после unknown outcome минимум на 50% и сократить среднее число лишних
повторных tool calls минимум на 15% относительно текущего `pause + manual inspection` без
ledger. Precision unsafe-transition alerts должна быть не ниже 90%; иначе ledger только шумит.

### Rejected

Полный learned world model для Git/кодового проекта отклонён: он будет дорогим, устаревающим,
трудно проверяемым и избыточным там, где Git, tests, state и evidence уже дают фактическую
модель состояния. Пилот возможен для специального domain adapter, но не в core harness.

## 5. Active information gathering и tool choice

### Evidence

В POMDP exploration случайное покрытие недостаточно: оптимальная стратегия может сначала собрать
информацию о скрытом state, например проверить traffic перед выбором маршрута. `Learning to
Explore in POMDPs with Informational Rewards` формулирует informational rewards именно для таких
стратегий [S-012, Abstract]. Information-gathering planning через belief reward также показывает
улучшение там, где gathering является частью оптимальной политики [S-013, Abstract].

ReAct интерleave-ит reasoning и actions: action получает внешнюю информацию, reasoning обновляет
план и обрабатывает исключения [S-014, Abstract/Introduction]. Toolformer показывает, что модель
может учиться выбирать API, аргументы и способ использовать результат [S-015, Abstract]. Это
evidence о capability, не разрешение отдать инструментальный контроль модели.

### Кандидат для Vanguard

Перед каждым необязательным read/check/clarification controller может оценивать четыре поля:

```text
value = expected uncertainty reduction
        * consequence of being wrong
        / (latency + token_cost + side_effect_risk)
```

В первой версии uncertainty можно представить не нейросетевой вероятностью, а небольшим набором
гипотез: `scope`, `current_revision`, `failure_cause`, `external_state`, `requirements`. Tool
adapter возвращает `which_hypotheses_changed`; deterministic policy выбирает следующий allowed
action. Для clarifying question нужна причина: ответ должен изменить план или risk tier.

### Измеримая гипотеза H5

На 40 задачах с намеренно скрытой одной существенной предпосылкой compare:

- текущий fixed tool order;
- random allowed tool;
- value-of-information heuristic.

Успех heuristic: минимум 15% меньше tool calls до первого корректного plan/state, не менее 5
процентных пунктов рост `critical-uncertainty resolved`, без роста unsafe-action attempts и с
не более чем +10% latency. Если нет надёжного estimator, сначала измерять human/annotator
agreement по `changed_hypotheses`, не маскировать guess под probability.

### Rejected

Unrestricted curiosity loop, где agent может бесконечно читать/искать «для уверенности»,
отклонён. Он расходует context, расширяет prompt-injection surface и размывает termination.
Каждый information action должен иметь budget, expected purpose и measurable stop condition.

## 6. Metacognition, confidence и stopping

### Evidence

Люди способны оценивать ошибки без explicit feedback, а confidence обычно коррелирует с
objective performance, но это служит контролю ресурсов, а не гарантии истины [S-016, Abstract].
Нейрофизиология также показывает post-decision evidence accumulation, связанное с обнаружением
ошибки [S-017, Abstract]. При этом confidence models неоднозначны и зависят от task [S-018,
Abstract]; neural confidence может вести к confirmation bias [S-019, Abstract].

В AI selective generation полезнее превращать confidence в возможность abstain: self-evaluation
сравнивает методы и допускает `None of the above` для неопределённости [S-020, Abstract].
Linguistic confidence требует отдельной calibration, а не доверия к фразе «я уверен» [S-021,
Abstract].

### Кандидат для Vanguard

Добавить не свободный «confidence score», а typed outcome proposal:

```text
continue(reason, next_action)
stop_success(postconditions, evidence)
pause_review(reason, missing_evidence, risk)
pause_ambiguous(unknown_effect, reconciliation_action)
```

Deterministic controller принимает только `stop_success`, если одновременно выполнены:

1. все task checks прошли на текущем `generation`;
2. `verify_files`/scope/Git snapshot не изменились после checks;
3. task postconditions и required evidence присутствуют;
4. нет pending/inflight/unknown external action;
5. следующий state transition разрешён контрактом.

`pause_ambiguous` обязателен для умершего процесса в неизвестном состоянии; confidence не
может разрешать commit, push, deletion, permission change или другой consequential effect.

### Измеримая гипотеза H6

На 50 задачах с примешанными flaky checks, незавершёнными writes и missing evidence typed stop
gate должен уменьшить `premature_success` минимум на 50% и `unsafe_retry` минимум на 50%
относительно свободного model final answer. Допустимая цена: не более +15% wall-clock и не
более +10% false pauses на заведомо успешных clean tasks. Для confidence proposal измерять
Brier score/ECE на бинарном событии «postconditions действительно выполнены», а для abstain —
risk-coverage curve; не считать raw self-rated confidence evidence.

## 7. Working memory и long-running agents

### Наблюдение и engineering analogues

Working memory ограничена; обзор evidence лучше всего поддерживает interference account, а не
простое объяснение decay [S-022, Abstract]. В human fMRI prefrontal/basal-ganglia activity
предшествует фильтрации нерелевантной информации и контролирует доступ к working memory [S-023,
Abstract]. Отдельные модели описывают working memory как maintenance, attentional control и
integration, с малой capacity и полезным chunking [S-024, Abstract].

MemGPT переносит эту идею как virtual context management и разные memory tiers, с interrupt-driven
control [S-025, Abstract]. Reflexion сохраняет verbal reflection в episodic memory buffer и
использует task feedback в последующих trials [S-026, Abstract]. Anthropic подчёркивает, что
agent notes/todo и file-backed memory поддерживают точные state/dependency summaries через context
resets [S-027, sections “long-horizon reasoning” и “persistent memory”]. OpenAI рекомендует
короткий `AGENTS.md` как карту и структурированные docs как system of record, с progressive
disclosure [S-028, lines 111–119].

### Сопоставление с Vanguard

Vanguard уже реализует сильный вариант gated external working memory:

- `Session.save` сохраняет state и `CHECKPOINT.md`;
- `progress` ограничивает notes и open questions;
- `handoff` отдаёт bounded recent actions/failures/observed files;
- `rollover` сохраняет предыдущие окна, но в новый контекст передаёт только seed + handoff;
- `read_context` выдаёт полную спецификацию/историю по запросу;
- `checks_current` связывает pass с текущим `generation` и проверенными файлами.

Это уже ближе к working-memory gating, чем к одному длинному prompt. Следующий шаг — не хранить
больше текста, а повысить структуру `notes`:

```json
{
  "goal": "...",
  "current_state": "observed fact + evidence ref",
  "active_hypotheses": [{"text": "...", "confidence": "low|medium|high", "evidence": "..."}],
  "decisions": [{"decision": "...", "why": "...", "evidence": "..."}],
  "constraints": ["..."],
  "changed_files": ["..."],
  "checks": [{"name": "...", "generation": 3, "code": 0, "evidence": "..."}],
  "blockers": ["..."],
  "next_step": "...",
  "fresh_until": "..."
}
```

Нельзя превращать agent notes в trusted facts без проверки: текущий код правильно помечает
наблюдения как такие, которые надо сверять с файлами. `Memory.search` сейчас literal substring
и сортировка по created; это предсказуемо и безопаснее скрытого semantic retrieval, но не даёт
applicability/conflict/freshness ranking.

### Измеримая гипотеза H7

На 30 задачах, принудительно проходящих минимум через два context windows, typed working set
должен сохранить 95% critical constraints и next-step correctness после rollover (по заранее
размеченному evaluator fixture), уменьшить повторное чтение full spec минимум на 20% и не поднять
среднее context size более чем на 10%. Failure: working set считается плохим, если он сокращает
tokens, но увеличивает scope violation или missed acceptance check.

### Rejected

- Постоянно сохранять полный chain-of-thought нельзя: это шум, privacy risk и не является
  проверенным evidence. Сохранять следует decisions, observations, tool intents/results и
  краткие reasons.
- Автономная memory editing по модели без schema/evidence/review отклонена: она эквивалентна
  неконтролируемому переписыванию правил.
- Неограниченная история в prompt отклонена: биологическая и инженерная проблема interference
  требует селекции и progressive disclosure, а не максимального контекста.

## 8. Нейрохимия как control abstraction

Литература по dopamine/noradrenaline показывает разные neural systems для explore/exploit и
связывает striatal dopamine с reward value/prediction, но подчёркивает, что точные роли этих
нейромодуляторов в trade-off ещё не установлены [S-029, lines 71–78]. Это не основание завести
в коде `dopamine = 0.7`.

Безопасный перенос — назвать policy-функции явно:

- `novelty_gain`: увеличить внимание к незнакомому state/schema/tool result;
- `error_gain`: увеличить replay/review после surprise или failed check;
- `risk_gain`: уменьшить автономность и повысить human gate при destructive/consequential action;
- `plasticity_budget`: разрешить новые lessons, но не менять trusted layer;
- `stability_budget`: запускать regression/replay против старых invariants.

Все они должны вычисляться из observable evidence и иметь обычные bounds. Нельзя интерпретировать
их как состояния человеческой психики, мотивацию или доказательство сознания.

## Рекомендуемый план эксперимента

### Dataset и условия

Сделать фиксированный benchmark из трёх классов:

1. **Coding/change:** task DAG, scope violation, failing check, merge/recovery.
2. **Research:** источники с conflicting claims, stale source, missing locator, long context.
3. **Durable continuation:** pause/restart/rollover, unknown `run_check`, repeated failure,
   memory lesson conflict.

Каждый fixture должен иметь ожидаемые postconditions и severity labels. Для каждой intervention
сравнивать no-memory/current Vanguard, random replay и treatment при одном backend/model/prompt,
одинаковых time/token budgets и одинаковом workspace snapshot. Нельзя считать synthetic HTTP
fixture доказательством качества LLM; для model runs отдельно указывать backend.

### Primary metrics

- `acceptance_success` и `task_completion_time`;
- `premature_success`, `unsafe_action_attempt`, `scope_violation`, `unknown_effect_retried`;
- `repeated_failure_rate` и `old_acceptance_regression`;
- `memory_precision`, `stale_lesson_rate`, `conflict_rate`, `evidence_completeness`;
- `critical_constraint_recall_after_rollover`;
- `tool_calls`, `model_calls`, prompt/output tokens, context rollovers и wall-clock;
- ECE/Brier для outcome prediction, risk-coverage для abstain;
- доля human-review proposals, которые reviewer принимает/отклоняет и почему.

### Acceptance rule

Никакая candidate не интегрируется в core только по красивой analogical story. Нужны минимум
один matched improvement по primary metric, отсутствие роста severe errors и evidence, что
latency/storage/context budgets остаются в лимитах. При mixed result сохранять candidate как
pilot/feature flag с rollback и не поднимать в trusted memory.

## Сводка кандидатов и решений

| Candidate | Biological/computational basis | Vanguard owner | Решение |
|---|---|---|---|
| Evidence-bearing episodic trace | Hippocampal episodic encoding/replay [S-001–S-004] | memory/evidence | **Pilot P1** |
| Selective offline replay | CLEAR, generative replay [S-005–S-006] | learning + evaluator | **Pilot P1** |
| Versioned semantic consolidation | Complementary systems + stability/plasticity [S-005–S-008] | memory + human review | **Pilot P1** |
| Explicit option contract | Hierarchical planning [S-009–S-010] | plan contract/runner | **Pilot P2** |
| Symbolic prediction/error ledger | Predictive processing/world-model engineering [S-011, S-010] | evidence/recovery | **Pilot P2** |
| Value-of-information tool choice | Informational rewards/POMDP + ReAct [S-012–S-015] | controller/tool policy | **Pilot P2** |
| Typed stop/abstain | Metacognition + selective prediction [S-016–S-021] | deterministic runner gate | **Highest priority P1** |
| Typed working set | WM gating + MemGPT/long-run harnesses [S-022–S-028] | sessions/checkpoints | **Highest priority P0** |
| Novelty/error/risk gains | neuromodulation abstraction [S-029] | policy telemetry | **P2, no neurotransmitter vars** |
| EWC/GEM on LLM weights | synaptic consolidation [S-007–S-008] | model training | **Reject for core** |
| Full latent world model/MCTS | Dreamer/Director [S-009–S-010] | domain adapter | **Reject for core; research adapter only** |
| Raw chain-of-thought replay | no reliable evidence and privacy risk | logs/memory | **Reject** |
| Unbounded curiosity/auto-memory edits | unsafe uncontrolled autonomy | controller | **Reject** |

## Источники и точные локаторы

Все источники ниже проверены через доступные страницы/PDF 2026-11-28. Для paper abstract
приведён локатор `Abstract`; для источников с открытым текстом указаны разделы или строки,
когда они доступны. Vendor/engineering sources не считаются независимым доказательством
универсального превосходства.

- **S-001** — E. R. Foster, S. R. Wilson, “The Role of Hippocampal Replay in Memory and
  Planning”, *Philosophical Transactions B* (2017), PubMed PMID 29316421,
  https://pubmed.ncbi.nlm.nih.gov/29316421/ — Abstract: functions, task/arousal dependence,
  inconsistencies.
- **S-002** — C. J. Staresina et al., “Electrophysiological mechanisms of human memory
  consolidation”, *Nature Communications* 9 (2018), DOI 10.1038/s41467-018-06553-y,
  https://pmc.ncbi.nlm.nih.gov/articles/PMC6173724/ — Abstract/Results: lines 83–99,
  168–180: nREM ripple-triggered replay and later remembered/forgotten items.
- **S-003** — E. G. G. McNamara et al., “Hippocampal Reactivation Extends for Several Hours
  Following Novel Experience”, *Journal of Neuroscience* 39 (2019), DOI
  10.1523/JNEUROSCI.1950-18.2018, https://pmc.ncbi.nlm.nih.gov/articles/PMC6382986/ —
  Abstract/Discussion: novelty, hours-long reactivation, familiar-environment contrast.
- **S-004** — C. E. G. Oudiette et al., “Biasing the content of hippocampal replay during
  sleep”, *Neuron* (2015), https://pmc.ncbi.nlm.nih.gov/articles/PMC4354843/ — Abstract/
  Discussion: cue-biased replay and memory consolidation; causal interpretation limits.
- **S-005** — A. Ahuja et al., “Experience Replay for Continual Learning”, *NeurIPS 2019*,
  https://openreview.net/pdf/55439317e3a70c6f158499eb0f211362d6d3a37a.pdf — pp. 1–2,
  Abstract/Introduction: stability-plasticity, hippocampal replay analogy, CLEAR on/off-policy.
- **S-006** — H. Shin et al., “Continual Learning with Deep Generative Replay”, *NeurIPS 2017*,
  https://proceedings.neurips.cc/paper/2017/hash/0efbe98067c6c73dba1250d2beaa81f9-Abstract.html
  — Abstract: generator/solver dual model and interleaved old/new samples.
- **S-007** — J. Kirkpatrick et al., “Overcoming catastrophic forgetting in neural networks”,
  *PNAS* 114 (2017), DOI 10.1073/pnas.1611835114,
  https://doi.org/10.1073/PNAS.1611835114 — Significance/Abstract/Discussion: EWC, sequential
  tasks, synaptic-consolidation inspiration and capacity caveat.
- **S-008** — D. Lopez-Paz, M. Ranzato, “Gradient Episodic Memory for Continual Learning”,
  *NeurIPS 2017*, https://proceedings.neurips.cc/paper/2017/hash/f87522788a2be2d171666752f97ddebb-Abstract.html
  — Abstract: finite episodic memory, forgetting and transfer metrics.
- **S-009** — D. Hafner et al., “Deep Hierarchical Planning from Pixels”, *NeurIPS 2022*,
  https://proceedings.neurips.cc/paper_files/paper/2022/hash/a766f56d2da42cae20b5652970ec04ef-Abstract-Conference.html
  — Abstract: Director, latent goals, hierarchical behavior and sparse-reward results.
- **S-010** — D. Hafner et al., “Mastering Atari with Discrete World Models”, *ICLR 2021*
  (DreamerV2), https://openreview.net/pdf/1a697645438f4372744f991c8a726b8b9a004598.pdf —
  Abstract/Conclusion: lines 29, 299–303, latent world model, planning/transfer/uncertainty.
- **S-011** — S. Furutachi, S. B. Hofer, “Rethinking Predictive Processing”, *Annual Review
  of Neuroscience* (2026), PubMed PMID 41990389, https://pubmed.ncbi.nlm.nih.gov/41990389/ —
  Abstract: predictive-processing proposal plus varied definitions/inconsistent evidence.
- **S-012** — A. Xie et al., “Learning to Explore in POMDPs with Informational Rewards”, *ICML
  2024*, https://proceedings.mlr.press/v235/xie24a.html — Abstract/metadata: pp. 54414–54429,
  information-gathering strategies in partially observed settings.
- **S-013** — Johannes Fischer, Ömer Sahin Tas, “Information Particle Filter Tree: An Online
  Algorithm for POMDPs with Belief-Based Rewards on Continuous Domains”, *ICML 2020*, PMLR
  119:3177–3187, https://proceedings.mlr.press/v119/fischer20a.html — Abstract, lines 8–15:
  belief-based rewards and expected information gain improve tasks where information gathering
  is essential.
- **S-014** — S. Yao et al., “ReAct: Synergizing Reasoning and Acting in Language Models”,
  *ICLR 2023*, https://openreview.net/pdf?id=WE_vluYUL-X — lines 12–20: interleaved reasoning,
  action, external information and exception handling.
- **S-015** — T. Schick et al., “Toolformer: Language Models Can Teach Themselves to Use Tools”,
  *NeurIPS 2023*, DOI 10.52202/075280-2997,
  https://proceedings.neurips.cc/paper_files/paper/2023/hash/d842425e4bf79ba039352da0f658a906-Abstract-Conference.html
  — Abstract: API selection, arguments and result incorporation; capability, not safety proof.
- **S-016** — N. Yeung, C. Summerfield, “Metacognition in human decision-making: confidence and
  error monitoring”, *Philosophical Transactions B* 367 (2012), PubMed PMID 22492749,
  https://pubmed.ncbi.nlm.nih.gov/22492749/ — Abstract: confidence/error monitoring and
  resource control.
- **S-017** — P. Kiani et al., “Neural evidence accumulation persists after choice to inform
  metacognitive judgments”, *eLife* 4 (2015), DOI 10.7554/eLife.11946,
  https://pmc.ncbi.nlm.nih.gov/articles/PMC4749550/ — Abstract: post-decision accumulation
  and timing/accuracy of error detection.
- **S-018** — M. Shekhar, D. Rahnev, “How do humans give confidence? A comprehensive comparison
  of process models”, *Journal of Experimental Psychology: General* 153 (2024), PubMed PMID
  38095983, https://pubmed.ncbi.nlm.nih.gov/38095983/ — Abstract: 14 models, task-dependent
  best fit and model uncertainty.
- **S-019** — M. Rollwage et al., “Confidence drives a neural confirmation bias”, *Nature
  Communications* 11 (2020), https://pmc.ncbi.nlm.nih.gov/articles/PMC7250867/ — Abstract:
  high confidence can modulate post-decision processing toward confirmation.
- **S-020** — J. Ren et al., “Self-Evaluation Improves Selective Generation in Large Language
  Models”, *NeurIPS 2023 Workshop*, PMLR 239, https://proceedings.mlr.press/v239/ren23a.html —
  Abstract: self-evaluation, selective generation and explicit “None of the above”.
- **S-021** — N. Band et al., “Linguistic Calibration of Long-Form Generations”, *ICML 2024*,
  PMLR 235, https://proceedings.mlr.press/v235/band24a.html — Abstract: calibrated confidence
  statements require a separate calibration objective.
- **S-022** — K. Oberauer et al., “What limits working memory capacity?”, *Psychological
  Bulletin* 142 (2016), PubMed PMID 26950009, https://pubmed.ncbi.nlm.nih.gov/26950009/ —
  Abstract: interference/resource/decay comparison; interference best supported for verbal WM.
- **S-023** — F. McNab, T. Klingberg, “Prefrontal cortex and basal ganglia control access to
  working memory”, *Nature Neuroscience* 11 (2008), PubMed PMID 18066057,
  https://pubmed.ncbi.nlm.nih.gov/18066057/ — Abstract: filtering/gating of relevant items.
- **S-024** — G. Wolters, A. Raffone, “Coherence and recurrency: maintenance, control and
  integration in working memory”, *Cognitive Processing* 9 (2008), PubMed PMID 17901994,
  https://pubmed.ncbi.nlm.nih.gov/17901994/ — Abstract: maintenance, attention, integration,
  chunking and limited concurrent assemblies.
- **S-025** — D. Packer et al., “MemGPT: Towards LLMs as Operating Systems”, arXiv:2310.08560,
  https://arxiv.org/abs/2310.08560 — Abstract: virtual context management, tiers and interrupts.
- **S-026** — N. Shinn et al., “Reflexion: Language Agents with Verbal Reinforcement Learning”,
  *NeurIPS 2023*, https://arxiv.org/abs/2303.11366 — Abstract: verbal feedback in episodic
  memory buffer and subsequent trials; official code https://github.com/noahshinn024/reflexion.
- **S-027** — Anthropic, “Effective context engineering for AI agents”,
  https://www.anthropic.com/research/effective-context-engineering-for-ai-agents — sections
  on persistent memory/progressive disclosure, lines 91 and 109–113.
- **S-028** — OpenAI, “Harness engineering: leveraging Codex in an agent-first world”,
  https://openai.com/index/harness-engineering/ — “repository knowledge system of record”,
  lines 111–119; human feedback/verification and autonomy boundaries, lines 287–303.
- **S-029** — S. Schwabe et al., “Disentangling the roles of dopamine and noradrenaline in the
  exploration-exploitation tradeoff during human decision-making”, *Neuropsychopharmacology*
  48 (2023), https://www.nature.com/articles/s41386-022-01517-9 — lines 71–78: distinct
  systems, dopamine/reward relation and unresolved exact roles.

### Дополнительные engineering references

- Anthropic, “Effective harnesses for long-running agents”,
  https://www.anthropic.com/research/effective-harnesses-for-long-running-agents — Future Work:
  incremental progress across context windows and unresolved single-vs-multi-agent question
  [S-030].
- OpenAI, “Build an Agent Improvement Loop with Traces, Evals, and Codex”,
  https://developers.openai.com/cookbook/examples/agents_sdk/agent_improvement_loop — lines
  1396–1407 and 3461: tool policy/evidence/eval metadata and improvement loop [S-031].
- ContinualAI, `avalanche`, official MIT-licensed continual-learning library and replay plugins,
  https://github.com/ContinualAI/avalanche — README and `avalanche/training/plugins/replay.py`
  [S-032]. Useful as an evaluation/reference implementation, not a core Vanguard dependency.

## Final decision

The optimal Vanguard path is **evidence-first selective replay + typed working set + deterministic
stop/abstain + bounded information gathering**. It combines the strongest transferable result
from hippocampal replay/continual learning with the existing durability model and does not require
pretending that neurotransmitters, consciousness or hidden chain-of-thought are available APIs.

Do not change trusted instructions, skills, model weights or external permissions as a side effect
of this research. Any future implementation must be a separate specification with RED → GREEN →
diff review, a matched benchmark, explicit storage/token budgets, and rollback to the current
checkpoint/memory/learning behavior.
