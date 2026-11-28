# Узкий аудит durable-архитектуры Codex → Vanguard → Hermes

Дата среза: 2026-11-28. Область аудита: `docs/ARCHITECTURE.md`, charter/protocol/synthesis
этого workspace и текущие `runner.py`, `contracts.py`, `agents.py`; для проверки human gates
также просмотрены точки запуска MCP/CLI. Новые внешние источники не добавлялись: ниже используются
только source IDs уже зарегистрированных в `sources.jsonl`. Код, shared ledgers, `state.json` и
`synthesis.md` не изменялись.

После этого аудита координатор реализовал P0 goal-lifecycle follow-up: run state теперь хранит
`goal.revision/history`, controller обновляет его на resume/task/finish/interruption, а `GOAL.md` и
lifecycle manifest получают финальный статус. Остальные замечания ниже — approvals/capabilities,
ambiguous side effects и supervisor — остаются открытыми и не считаются исправленными этим срезом.

## Вывод

Модель корректна как durable batch/workflow controller с ручным продолжением: Codex — client и
approval surface, Vanguard — единственный владелец плана, DAG, Git, checks, evidence и resume,
Hermes — заменяемый planner/worker. Она пока некорректна как обещание автономного многочасового или
многодневного сервиса: после закрытия Codex запущенный detached-процесс может продолжать работу, но
после его падения, перезагрузки хоста или внешнего вмешательства продолжение требует явного
`resume`; watchdog, lease и автоматический supervisor отсутствуют.

Главные незакрытые границы:

1. Goal материализуется в `plan.json`, `lifecycle.json`, `GOAL.md` и worker context, но не живёт
   как обновляемое состояние run. `GOAL.md` остаётся со статусом `active` и первоначальным
   `next_action` после `complete`, `paused` или `failed`; controller не записывает переходы goal.
2. Human gate существует перед запуском/возобновлением через MCP, но не является сквозным
   controller-enforced протоколом. Release/security stages не блокируют runner, прямой CLI `run`
   обходит MCP-проверку, а risk-review и `human_gate_required` в основном объявляются моделью.
3. Checkpoint хорошо защищает tool-level продолжение LocalWorker, но внешний runner не пишет
   intent/result для каждого acceptance check и merge. Crash между Git-операцией и `state.json`
   намеренно останавливает resume; это безопасно, но recovery остаётся ручной и не классифицируется
   отдельным `unknown` состоянием.

## Наблюдения по локальному коду

### Boundary и routing

- `contracts.validate` проверяет версию плана, bounded goal, task DAG, writable paths и argv
  checks (`src/vanguard/contracts.py:39-127`). План без goal получает fallback; план с goal
  структурно проверяется, но его `next_action` не обязан быть ID существующей задачи, а начальный
  статус может быть `paused`, `completed` или `failed`.
- Hermes planner действительно отделён от OpenAI-compatible `ChatClient`: `HermesClient` вызывает
  `hermes chat` с `query-file`, `oneshot`, `safe-mode`, пустым toolset, одним turn и run budget
  (`src/vanguard/agents.py:653-679`). Hermes worker получает отдельный `HERMES_HOME`, явный provider,
  `query-file`, `oneshot`, `file,terminal`, ограничение turns и run budget
  (`src/vanguard/agents.py:540-569`). Это соответствует заявленной роли adapter, но provider/auth
  readiness не доказывается наличием CLI.
- Цепочка Codex → Hermes не является глобальным default: MCP `prepare_task` по умолчанию выбирает
  profile `hermes` (`src/vanguard/mcp_server.py:68-79`), тогда как `harness.toml` по умолчанию
  назначает роли `lmstudio`, а интерактивный launcher предлагает Codex или LM Studio
  (`harness.toml:14-32`, `src/vanguard/launcher.py:402-414`). Для аудируемой схемы профиль должен
  быть явно записан в lifecycle/runtime и не меняться при resume.

### Goal и durable state

- `prepare_request` сохраняет goal в lifecycle, runner создаёт `GOAL.md`, а worker получает тот же
  объект в context (`src/vanguard/launcher.py:68-94`, `src/vanguard/runner.py:140-149,188-195`).
  Это хороший intake/handoff seam и исправляет прежний пробел, описанный в старом synthesis.
- В `runner.py` состояние run содержит `status` и task records, но не controller-owned goal history;
  после merge/finish меняются task/run statuses, не goal (`src/vanguard/runner.py:246-250,326-350`).
  Поэтому утверждение synthesis о том, что goal status меняется только durable controller events,
  описывает целевую архитектуру, а не текущее поведение.
- Worker не может сам поставить глобальный success: его результат проходит повторные acceptance
  checks, scope checks, commit, merge и integration checks (`src/vanguard/runner.py:196-214,216-250,
  326-342`). Это сильная часть модели.

### Checkpoint, resume и failure/recovery

- `Session` атомарно сохраняет checkpoint, files digests, pending tool, intent/result journal,
  progress notes и оконные архивы (`src/vanguard/sessions.py:27-99`; atomic write:
  `src/vanguard/storage.py:8-24`). При restart проверяются fingerprint task/spec, тот же worktree и
  observed file hashes (`src/vanguard/sessions.py:35-69,111-136`). Это предотвращает повтор write
  после успешно завершившегося atomic replace и не перезапускает ambiguous worker `run_check`
  (`src/vanguard/sessions.py:111-130`).
- Runner сохраняет OS lock, plan hash, integration HEAD, worktree/branch identity и не запускает
  merged tasks повторно (`src/vanguard/runner.py:20-48,96-126,152-173`). Failed tasks повторяются
  только через `--retry-failed` в новом worktree; это консервативно и сохраняет старую попытку.
- Слой checkpoint не охватывает целиком `perform`: после возврата worker внешний `run(...)` для
  checks и Git merge происходят до следующего snapshot state (`src/vanguard/runner.py:196-214,
  216-249`). При падении в этом окне resume fail-stops по HEAD/clean checks, но state, event log,
  evidence и Git могут требовать ручного reconciliation. Это fail-safe, не exactly-once.
- Detached launch действительно отделяет процесс от окна клиента (`src/vanguard/mcp_server.py:199-227`),
  но `task_status` лишь определяет жив ли PID, а `resume_task` запускается отдельно после
  `paused|failed|interrupted|blocked` (`src/vanguard/mcp_server.py:115-130,156-182`). Нет heartbeat,
  stale-run lease, host-reboot recovery или автоматического scheduler.

### Human gates и least privilege

- MCP перед запуском/resume требует approval для `high`, `unassessed` или любого плана с
  `human_gate_required != false` (`src/vanguard/mcp_server.py:241-246,87-113,156-182`). Plan hash
  защищает от изменения плана после review.
- Но approval не записывается как durable decision с actor/time/plan hash; нет отдельного gate перед
  release/integration. Lifecycle помечает `security_review` и `release` как `review_required`, но
  runner эти стадии не проверяет (`src/vanguard/launcher.py:82-94`; `src/vanguard/runner.py:266-350`).
  Прямой CLI `run` создаёт `Orchestrator` без MCP approval predicate
  (`src/vanguard/cli.py:347-401`).
- Hermes worker получает terminal capability, а scope проверяется после работы. Prompt просит не
  выходить за declared paths, но post-hoc scope check не предотвращает сетевой, destructive или
  permission side effect, выполненный командой до обнаружения нарушения. Следовательно, plan risk
  review нельзя считать полноценной capability boundary.

## Supported claims и source IDs

Это не новые claims в ledger; source IDs ниже уже существуют в workspace.

| Claim | Поддержка | Аудиторское следствие |
|---|---|---|
| Context rollover сам по себе не делает долгую работу coherent; нужны initializer, малые increments, progress artifacts и clean state. | `C-001`; `S-001` (раздел о long-running agent problem, initializer и incremental sessions), `S-002` (context resets и harness assumptions). | LocalWorker/session handoff — правильное направление, но внешний run lifecycle должен иметь такой же durable handoff. |
| Hermes CLI имеет подходящие controller primitives: query-file/oneshot, explicit provider, bounded turns и run budget. | `C-003`; `S-003` (раздел `hermes chat options`). | Текущая Hermes routing реализация соответствует adapter-модели; это не доказательство качества модели или успешной auth. |
| Provider и credentials независимы от client/orchestrator; установленный Hermes не означает working model route. | `C-004`; `S-004` (inference providers и Codex OAuth), `S-005` (provider/credential configuration), `S-006` (provider setup). | Нужен отдельный preflight/provider diagnostic и сохранение provider/model/version в run evidence. |
| Durable ownership должна быть single-controller: controller держит goal/DAG/checkpoints/checks/merge/resume, worker — task/worktree, client — dialog/approval UX. | `C-005`; `S-001` (initializer/agent separation и clean state), `S-009` (approval boundaries). | Архитектурное разделение Vanguard/Hermes верно; recursive second scheduler не нужен. |
| Provenance должна оставаться machine-actionable и traceable через entities/activities/agents, а review protocol и deviations — видимыми. | `C-006`, `C-007`; `S-010` (FAIR abstract), `S-011` (PROV entities/activities/agents), `S-013` (protocol и transparent reporting). | Research workspace и claim→source validation — подходящий слой; он не должен автоматически продвигать выводы в shared KB. |
| Human oversight, provenance и pre-deployment testing — уместные controls для research-oriented harness. | `C-008`; `S-012` (MAP 2.2/2.3 и governance), `S-009` (approvals). | Один pre-run boolean gate недостаточен: нужны recorded, stage-specific gates и deterministic policy. |

## Риски

- **Высокий — stale goal / ложное завершение.** Run может иметь `state.status=complete`, но
  `GOAL.md` всё ещё сообщает `active`; `next_action` не отражает следующую задачу или completion.
  Новый клиент, читающий goal artifact, может принять неверный handoff.
- **Высокий — gate bypass и модельный risk declaration.** MCP gate можно обойти прямым CLI; даже
  внутри MCP модель может классифицировать риск как low и получить terminal-capable worker без
  отдельного operation gate.
- **Высокий — неоднозначный внешний side effect.** Crash/restart между acceptance command, Git
  merge и state snapshot безопасно останавливает процесс, но не доказывает, что command не успела
  изменить внешнюю систему. Повторный `--retry-failed` может быть опасен без reconciliation.
- **Средний/высокий — false durability.** Закрытие Codex переживает detached worker, но смерть
  процесса/хоста требует ручного resume; много дней непрерывной работы не гарантируются.
- **Средний — provider drift.** Hermes planner и worker используют explicit provider, но текущая
  проверка не формирует ясный durable verdict `installed / authenticated / reachable / executed`.
- **Средний — source/synthesis drift.** Старый synthesis смешивает целевую goal state machine с
  уже реализованным intake. Без этого аудита reviewer мог принять design intent за runtime fact.

## Concrete recommendations

### P0: сделать goal и approvals controller-owned

1. Ввести в run `state.json` версионируемый `goal` с `status`, `objective`, criteria, `next_action`,
   revision и history. Controller должен обновлять его на task merge, pause, failure, blocked и
   final integration; `GOAL.md` писать из этой state machine. Начальный status — только `active`,
   `next_action` — task ID или явно типизированный gate. Проверять, что criteria покрыты checks и
   что model-provided goal не подменяет scope/checks.
2. Записывать approval decision, actor/context, timestamp и plan hash. Разделить как минимум
   `plan_review`, `execution`, `verification` и `release` gates; одинаково enforce-ить их в MCP и
   CLI/resume. При изменении plan, provider, worktree base или recovery verdict approval должен
   инвалидироваться.
3. Перенести risk/capability policy из model-declared `risk_review` в controller: default-deny для
   network, secrets, permission changes, destructive actions, external publishing и deployment;
   worker получает только явно разрешённые capabilities. Path scope должен оставаться отдельной
   проверкой, а не заменять side-effect policy.

### P1: закрыть recovery boundary и честно назвать режим долговечности

4. Добавить controller intent/result records вокруг worker launch, each acceptance command, merge и
   final integration check. Ввести `unknown`/`needs_reconciliation` отдельно от `failed`; до retry
   сверять Git tree/HEAD, checkpoint generation, evidence и declared external effects. Не обещать
   exactly-once там, где команда могла выполнить внешний side effect.
5. Добавить heartbeat/lease и read-only diagnostics для `running`; отделить режим “detached пока
   процесс жив” от режима “supervised multi-day service”. Если supervisor/OS service не входит в
   scope, явно задокументировать: после host/process exit нужен ручной `resume`, а human gates не
   запускаются автоматически.
6. Сделать Hermes preflight: CLI version, resolved executable, provider, auth/reachability и
   configured model; сохранить результат в lifecycle/runtime/evidence. Отдельно продолжать
   разделять routing fixture, controller fixture и live-provider run.

### P2: проверяемость

7. Заморозить acceptance matrix: normal run, context rollover, process kill после file replace,
   во время worker check, во время outer check, после merge commit до state save, stale worktree,
   provider unavailable, gate bypass, release gate и host restart. Метрики: goal persistence,
   duplicate side effects, unknown outcomes, recovery time, accepted result, scope/security errors,
   evidence completeness и provider availability.
8. Оставить текущий запрет на raw chain-of-thought: checkpoint должен хранить intent/result,
   observations, concise decisions, evidence и next action, а не скрытое reasoning.

Итоговый verdict: “Codex client → Vanguard controller → Hermes planner/worker” — правильная
архитектурная форма и уже частично работающий runtime seam. Для заявления о корректной
многочасовой/многодневной durable-системе нужно сначала закрыть P0; до этого корректное описание —
“durable, fail-stop, manually resumable batch workflow с pre-run approval”, а не autonomous
multi-day orchestration.
