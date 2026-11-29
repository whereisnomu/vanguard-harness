# Agent-evaluation gap note: Vanguard seams

Дата среза: 2026-11-29. Это локальный read-only аудит текущего checkout для задачи оценки
агентов. `research/philosophical-perspective-layer/` не просматривался. В рамках аудита не
запускались тесты и не менялись код, конфиги или другие research-файлы.

## Правило оценки

Использовано правило соседнего `notes/vanguard-gap-audit.md`: capability считается **есть**,
если её исполняет текущий controller/runtime и это проверяется повторяемым тестом; **частично**,
если артефакт или тестовый seam есть, но сквозное enforcement отсутствует; **нет**, если это
только рекомендация или ручная операция (`notes/vanguard-gap-audit.md:17-22`). Поэтому наличие
названия `trace`, `replay` или `eval` в документе само по себе не засчитывается.

## Короткий вывод

У Vanguard уже есть сильный controller/worker baseline: валидируемый goal/spec/DAG, worktree и
path ownership, параллельность только для непересекающихся задач, внешние acceptance checks,
integration re-checks, per-task/attempt checkpoints, run evidence, usage aggregation и optional
P1 dispatch policy/cost journal. Это подтверждает базовый контур `контракт → действие →
доказательство → проверка`.

Главный gap для оценки агентов — отсутствие единого evaluation record, связывающего run/task,
model/provider, tool call, checkpoint, evidence, artifact, check и human decision. Вместо него
есть несколько локальных журналов с разными схемами. Нет формальной state-machine модели и
полного набора transition/crash tests, canonical `trace_id`/parent links, controller replay
команды, встроенного system-eval manifest или run-scoped debug/inspect surface.

## Что уже является seam

| Область | Реальный seam и артефакт | Статус для agent evaluation |
|---|---|---|
| Run events | `Orchestrator.event()` append-ит UTC timestamp, имя события и поля в `events.jsonl` под lock; optional callback используется для `--progress` (`src/vanguard/runner.py:78-84`). Goal имеет отдельную history в `state.json`/`GOAL.md` (`src/vanguard/runner.py:89-117`). | Есть durable event surface, но это не canonical event schema: sequence, trace/span ID и parent links не добавляются автоматически. |
| Worker checkpoint | `checkpoints/<task>-<attempt>/state.json` хранит fingerprint, worktree, phase, messages, tool events, usage, pending/inflight, file hashes и notes; рядом пишутся `CHECKPOINT.md` и `journal.jsonl` (`src/vanguard/sessions.py:18-56`, `71-99`). | Есть полноценная per-attempt handoff/recovery основа. `journal` различает intent/result, но не является event-sourced run history. |
| Checkpoint recovery | Atomic write можно reconcile-ить по before/after hash; прерванный `run_check` переводится в `UncertainAction`, а не повторяется вслепую (`src/vanguard/sessions.py:101-136`). Context rollover архивирует окна и пишет handoff (`src/vanguard/sessions.py:150-203`). | Хороший reliability fixture seam; отсутствует общий reducer/replay поверх этих событий. |
| Outer resume/retry | Runner проверяет исходный plan hash, repo, integration HEAD и worker path; обычный resume продолжает сохранённую попытку, `--retry-failed` создаёт новую попытку/worktree (`src/vanguard/runner.py:255-283`). | Resume observable и тестируем, но recovery остаётся набором ветвлений runner-а, а не проверяемой state machine. |
| Task evidence | До/после worker сохраняются base и Git snapshots, RED output, worker result, checks, scope result, commit и post-commit snapshot (`src/vanguard/runner.py:352-407`). Merge evidence содержит commit, re-checks и integration snapshot (`src/vanguard/runner.py:409-447`). | Evidence достаточно для acceptance/debug by inspection, но нет общей provenance graph или обязательного evidence ID, на который ссылаются все события. |
| Model/worker evidence | LocalWorker пишет `agent-<task>-<attempt>.json` с model, `usage_by_call`, tool events и context sessions; Codex/Hermes сохраняют adapter/process output в своих evidence-файлах (`src/vanguard/agents.py:356-374`, `594-629`, `654-679`). | Есть raw-ish adapter evidence, но внутри файла нет canonical run/task/operation/trace identity; Codex/Hermes internals остаются opaque. |
| Control-plane metadata | P0 создаёт и при resume проверяет `run-envelope.json` и append-only `control-plane.jsonl` (`src/vanguard/runner.py:220-247`). Схема умеет policy/operation records, typed status, evidence refs, idempotency key и redacted payload digest (`src/vanguard/control_plane.py:216-260`, `352-442`). | Контракт и library tests есть. В обычном runner path `control-plane.jsonl` содержит только envelope; policy/operation API не образует автоматически полный trace. |
| Optional P1 dispatch | При `VANGUARD_CONTROL_PLANE=1` `dispatch.jsonl` журналирует allow/deny/review, correlation ID, attempt, usage и observed cost; unknown cost не превращается в zero (`src/vanguard/dispatch_evidence.py:58-81`, `118-176`). | Это самый близкий к evaluation telemetry seam, но optional, task-scoped и не universal: planner, controller Git/checks и внутренние действия Codex/Hermes остаются вне coverage (`docs/CONTROL-PLANE.md:3-7`, `100-111`). |
| Research checkpoint | Research workspace имеет отдельные `state.json`, `events.jsonl`, source/claim ledgers и допустимые phases; `checkpoint` обновляет state и append-ит событие (`src/vanguard/research.py:178-204`, `282-304`). | Хорошая source/claim provenance boundary, но отдельная схема и lifecycle; она не связывается автоматически с run/task/model evidence. |
| Usage | `vanguard usage` агрегирует LocalWorker traces и Codex CLI `turn.completed`; missing usage обозначается unknown, а при P1 добавляется `dispatch_cost` (`src/vanguard/cli.py:91-153`). | Tokens/calls/time и optional observed USD есть. Нет price-versioned accepted-result ledger, human rework, quality-adjusted cost или run-wide p95/TTD/TTR model. |

## Какие проверки действительно отделены от worker

Это реальная граница, но не независимый evaluator в строгом смысле:

1. RED check выполняется controller-ом до вызова `self.worker` и сохраняется отдельно
   (`src/vanguard/runner.py:360-369`).
2. После возврата worker controller сам повторяет все task checks, проверяет declared write
   scope, снимает Git snapshot и коммитит только после успешных checks
   (`src/vanguard/runner.py:390-406`). Поэтому worker не может сам заявить успех без внешней
   acceptance gate; это проверено `test_green_exit_without_passing_checks_is_failure` и
   `test_out_of_scope_changes_are_rejected` (`tests/test_runner.py:169-185`).
3. При merge controller повторяет checks текущей задачи и уже merged tasks в отдельном
   integration worktree, запрещает check-команде менять staged tree, затем запускает final
   integration checks (`src/vanguard/runner.py:417-435`, `534-545`). Это проверено отдельными
   integration-gate и staged-edit tests (`tests/test_runner.py:205-210`, `246-253`, `290-301`).
4. Независимые задачи реально стартуют конкурентно, а overlapping writable scopes сериализуются
   (`src/vanguard/runner.py:480-500`; `tests/test_runner.py:256-287`). Это independence по
   ownership/scheduling, не независимость по quality oracle.

Ограничение: LocalWorker может сам вызвать тот же predeclared `run_check`, а controller затем
повторяет ту же команду. Значит, checks отделены от worker call и подтверждают текущую файловую
ревизию, но не являются отдельным набором eval fixtures, вторым reviewer-агентом или независимой
реализацией oracle. Controller Git и acceptance checks также лежат вне P1 dispatch coverage
(`docs/CONTROL-PLANE.md:100-106`).

## Точные gaps для оценки агентов

### 1. State-machine tests: частичные сценарии вместо модели переходов

Документация описывает `pending → running → merged` и ветви `paused`/`failed`/`blocked`
(`docs/ARCHITECTURE.md:129-153`), а код меняет task/run statuses напрямую в нескольких местах
(`src/vanguard/runner.py:268-279`, `490-513`, `524-559`). Отдельно валидируется только множество
goal statuses (`src/vanguard/contracts.py:46-62`); общего enum/reducer/transition validator для
run + task + goal нет.

Уже покрыты важные examples: failed dependency → blocked, no-repeat merged worker, RED/green,
pause/resume, interruption after write, unknown interrupted check, external edit conflict,
stagnation pause и retry history (`tests/test_runner.py:157-223`, `tests/test_continuation.py:65-197`).
Но отсутствует state-machine test matrix, проверяющая:

- все legal/illegal transitions и согласованность run/task/goal status;
- duplicate, late и out-of-order event, monotonic sequence и idempotent reducer;
- crash windows между worker result, commit, merge, state write и `run_finished`;
- resume после повреждённого/неполного event или evidence record;
- distinction `completed|failed|unknown|negative|paused` на уровне controller effect, а не только
  в изолированном control-plane library.

Иными словами, recovery tests есть, но доказательства полной state machine нет.

### 2. Trace IDs: локальные correlation IDs, но нет единого trace graph

Идентификаторы уже есть в разных местах: `run_id` генерируется runner-ом
(`src/vanguard/runner.py:287-312`), P1 dispatch создаёт `correlation_id` формата
`run_id:journal-row` (`src/vanguard/dispatch_evidence.py:123-150`), а P0 operation contract
принимает `operation_id`/`idempotency_key` (`src/vanguard/control_plane.py:238-259`).

Gap — эти IDs не образуют обязательную сквозную связь. `runner.event()` не добавляет run/task
identity или sequence по умолчанию; LocalWorker trace содержит только model/usage/tools/session
(`src/vanguard/agents.py:356-359`); session journal хранит tool intent/result без trace/span ID
(`src/vanguard/sessions.py:71-99`). Нет parent/child relation вида
`run → task attempt → model/tool operation → evidence → artifact → check → human decision`, нет
trace completeness validator и нет pinned/redacting OTel-shaped adapter. Это соответствует
security note: модельные выводы, tool calls, provenance и runtime telemetry пока не образуют
детерминированный security control plane (`notes/security-and-standards.md:11-15`, `106-117`).

### 3. Replay: есть deduplication, но нет replay run

`ControlPlaneLog.append_operation()` возвращает `replay` для идентичной повторной записи и отклоняет
conflicting duplicate/idempotency conflict (`src/vanguard/control_plane.py:397-430`); тесты это
проверяют (`tests/test_control_plane.py:95-110`). Resume также не повторяет уже merged worker
(`tests/test_runner.py:213-223`), а P1 resume не пересчитывает старую стоимость
(`tests/test_control_plane_policy_evidence.py:145-165`).

Это не event-history replay: нет reducer, который читает run events/checkpoints и восстанавливает
controller state без повторного side effect; нет command/API `replay`, нет deterministic replay
fixture и нет read-back/reconciliation harness для external effect. `resume` — operational
continuation, а не replay. P1 correlation joins one dispatch decision/result/cost, но не весь run
(`docs/CONTROL-PLANE.md:82-87`).

### 4. Eval fixtures: deterministic checks есть, system eval suite отсутствует

Текущие behavioral tests и fixtures полезны: fake HTTP model/tool roundtrip
(`tests/test_agents.py:12-62`), scope/unknown-outcome/restart fixtures, browser loopback fixtures
и `tools/demo.py`, где явно указан deterministic `fixture (NO AI)` (`tools/demo.py:1-32`,
103-113`). В `legacy/eval/` также есть ручной A/B протокол и пять локальных cases
(`legacy/eval/README.md:1-11`, `legacy/eval/CASES.md:1-33`), но это сохранённый legacy workflow,
не gate текущего Vanguard runner.

Не найдено canonical machine-readable eval manifest/runner, который до model/policy change
прогоняет одинаковые implementation/research/review задачи и фиксирует accepted result, rework,
tool selection/arguments и cost. Нет встроенного набора indirect prompt injection, tool misuse,
malformed output, budget loop, citation/source-grounding, premature success и restart-from-
checkpoint cases как одного release gate. В текущем CLI нет команды `eval`; parser перечисляет
`run`, `resume`, `status`, `usage`, `learn`, `research` и другие operational commands, но не
`eval`, `replay` или `debug` (`src/vanguard/cli.py:237-318`).

### 5. Debug/inspection commands: status есть, forensic surface нет

`status` читает `state.json` и optional `coordination.json`; `usage` агрегирует counters; `--progress`
печатает только краткие lifecycle/tool messages (`src/vanguard/cli.py:271-274`, `441-455`,
`416-424`). Отсутствуют read-only команды для:

- просмотра event/checkpoint/dispatch timeline с фильтром task/attempt/correlation;
- проверки trace/evidence completeness и cross-file references;
- валидации run state/evidence без resume;
- объяснения «почему task paused/blocked/unknown» через causal chain;
- безопасного replay controller state или подготовки reconciliation report.

`doctor` и `research validate` остаются полезными, но не закрывают run-scoped forensic/debug gap.

## Сопоставление с двумя существующими research-файлами

Аудит подтверждает таблицу `synthesis.md`: goal/spec/DAG/checks и Git scope есть; checkpoint,
telemetry и eval — partial; accepted-result cost ledger и restore drill отсутствуют
(`research/ai-engineering-stack-2026-2027/synthesis.md:54-68`). Уточнение для текущего checkout:
после общей формулировки в synthesis действительно появились P0 run envelope и optional P1
dispatch journal, включая redaction, unknown cost и per-attempt correlation. Они закрывают часть
старого gap, но не превращают runner в полный trace/eval plane, поскольку coverage optional и
opaque routes/controller checks явно исключены.

С security/standards совпадает граница: worktree/path scope — не OS sandbox, а policy/identity,
signed provenance, AI-specific adversarial eval, trace/audit graph и egress/runtime isolation
остаются отдельными слоями (`notes/security-and-standards.md:17-30`, `106-117`). Для текущей
задачи особенно важны два вывода этой заметки: evaluation должен быть controller-side release
gate, а trace должен связывать goal/spec с tool/evidence/artifact без raw content; следующий
bounded pilot — synthetic tools, metadata-only trace, negative provenance test и 20-case
adversarial suite (`notes/security-and-standards.md:113-114`, `156-159`).

Таким образом, существующий synthesis не переоценивает Vanguard: его `Evals: частично` и
`Telemetry: частично` остаются правильными. Новая детализация — это не новый architectural gap,
а конкретизация, где именно он проявляется: отсутствуют state/replay/eval/debug seams, а trace
identity распадается между несколькими локальными IDs.

## Bounded follow-up для agent-evaluation

Не строить новый orchestrator. Минимальная следующая проверяемая граница должна быть отдельным,
read-only к текущему runtime набором:

1. state-transition matrix для run/task/goal и crash-window fixtures;
2. один redacted canonical trace envelope с `trace_id`, parent operation IDs и evidence refs;
3. machine-readable eval manifest для трёх классов задач плюс небольшая benign/adversarial set;
4. read-only `debug`/`replay` surface, где replay восстанавливает controller state и не повторяет
   side effect; unknown outcome остаётся на reconciliation.

Acceptance для этой границы: каждая side-effecting operation имеет run/task/attempt/operation,
status и evidence link; duplicate/out-of-order records fail closed; eval gate видит scope/tool/
restart failures; debug output может восстановить causal timeline без prompt/secret content.

