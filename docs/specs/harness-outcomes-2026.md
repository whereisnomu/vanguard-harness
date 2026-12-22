# Проверяемые результаты Vanguard: спецификация реализации

Дата: 2026-12-01. Статус: **план подготовлен; реализация не начата**.
Основание: пользователь запросил полный план и критерии приёмки, затем намерен подключить Luna;
после исполнения контроллер отдельно проверяет результат. Сейчас разрешена подготовка плана.

## Цель и границы

Сделать результат работы Vanguard наблюдаемым и независимо проверяемым для изменений ПО,
web UI и настройки приложения: исполнение начинается только при наличии нужных способностей,
каждый обязательный критерий связан с evidence, прерывание сохраняет понятное состояние,
оптимизация оценивается по времени до принятого результата.

Реализовать шесть последовательных milestones. Каждый имеет исполняемый JSON-план в
`examples/harness-outcomes-2026/plans/`, собственный gate и точные writable paths задач.
Следующий milestone начинается только от проверенной интеграции предыдущего. JSON-планы
валидируются текущим Vanguard; будущие поля контракта описаны ниже и не выдаются за уже
поддерживаемые возможности runtime.

В scope: strict opt-in contract планирования; backend/application capabilities; read-only audit
dirty tree; criterion/evidence; scorecard; управляемый loopback app; UI-приёмка; transactions
настройки; VS Code с одноразовым профилем; handoff; deadline; измеряемая оптимизация checks;
общая диагностика через CLI/MCP. Основной интерфейс остаётся клиентский чат.

Не входят: универсальное управление любым приложением, production deployment, внешняя отправка,
новая большая GUI оболочка, глобальное снятие loopback ограничений, learned router, автономная
promotion памяти/skills, обучение весов и автоматическое переключение provider. Доступный CUA
клиента не считается инструментом фонового worker. Generic native GUI adapter не заявляется:
нативная проверка VS Code выполняется контроллером через доступный клиентский UI инструмент.

## Наблюдаемые критерии завершения

| ID | Результат | Где проверяется |
|---|---|---|
| AC-01 | Старые v1 планы и run state работают; strict outcomes-v1 отклоняет неоднозначный/неполный новый план до dispatch | M1, M6 |
| AC-02 | Требования задачи сопоставлены с эффективным backend; unsupported/unknown возвращают blocker до worker/model call, без скрытого fallback | M1 |
| AC-03 | Read-only audit принимает dirty tree, фиксирует HEAD и fingerprint, не меняет HEAD/index/исходники и обнаруживает drift; write-run сохраняет прежний clean gate | M1 |
| AC-04 | Все обязательные критерии strict задачи имеют controller verdict и проверенные evidence pointers; missing/stale/unsafe evidence не становится pass | M2 |
| AC-05 | Evidence связан с run/task/attempt, criterion, exact candidate/build revision и источником наблюдения; worker self-report не даёт controller pass | M2 |
| AC-06 | Scorecard показывает accepted/attempted, retries, human correction, latency и usage coverage; неизвестные usage/cost остаются null/unknown | M2, M6 |
| AC-07 | Одноразовый web app запускается из task worktree, имеет bounded readiness, собственный loopback port и предсказуемую остановку только своих процессов | M3 |
| AC-08 | UI settings journey сохраняет значение после reload/restart; error/recovery и keyboard/focus проверены; артефакты привязаны к критериям | M3 |
| AC-09 | На 1280×800 и 390×844 проверены ready/loading/error; намеренные layout и keyboard дефекты обнаружены; visual baseline нельзя молча обновить | M3 |
| AC-10 | App transaction сохраняет before/intent/result/after и operation ID; unknown outcome сначала reconcile; rollback не затирает последующее чужое изменение | M4 |
| AC-11 | VS Code disposable profile: editor.tabSize 2→4, переоткрытие, file read-back и контроллерская UI-проверка; rollback возвращает 2, основной профиль не меняется | M4 |
| AC-12 | Handoff содержит статусы критериев, проверенную revision, changed artifacts, blockers и next action; fresh CLI call не называется native session resume | M5 |
| AC-13 | Whole-run deadline действует на очередь, workers и checks; после истечения нет нового dispatch, owned subprocess завершён в cancellation grace, checkpoint сохранён | M5 |
| AC-14 | Resume не обнуляет истраченный time budget и не повторяет unknown app effect; state мигрирует совместимо либо выдаёт явный blocker | M5 |
| AC-15 | Оптимизация checks сохраняет cross-task regression и mutation-during-check detection; reuse допускается только в том же неизменном candidate/context | M6 |
| AC-16 | Полный controller gate: релевантные tests/lint/demo, реальные UI и VS Code сценарии, diff/spec review, сравнение baseline; skipped live gate не считается выполненным | Все, M6 |

## Архитектурные решения и публичные контракты

Подробности решений — `docs/adr-harness-outcomes-2026.md`. Развивать существующие launcher,
runner, evaluation, control_plane, process и profiles. Новые узкие модули скрывают формат/IO,
но не образуют второй scheduler. Изменения общего `runner.py`, `agents.py`, `cli.py`,
`mcp_server.py` выполняются последовательно по DAG.

### Планирование и способности (M1)

Сохраняется version=1. Только явный `plan_contract: "outcomes-v1"` включает строгие правила.
Legacy без поля сохраняет текущую семантику. Новая задача дополнительно содержит:

```json
{
  "requires": ["files", "terminal"],
  "outcomes": [{"id": "save-persists", "criterion": "Значение переживает переоткрытие", "required": true}],
  "verification": [{"outcome_id": "save-persists", "check_index": 0}],
  "execution_budget": {"worker_seconds": 900, "max_new_attempts": 2}
}
```

Outcome IDs уникальны внутри task; verification ссылается на существующий check и outcome;
каждый required outcome покрыт. Лимиты положительны и bounded. Один task ≤6 literal writable
files (directory prefix требует пояснения), без shell-строк. Планировщик обязан дать небольшой
результат, критерий и test oracle; жёсткий размер diff/строк автоматически не угадывается.

`capabilities` описывает effective route, а не имя модели: `files`, `terminal`,
`local_browser`, `vision`, `native_ui`, `app_config`. Для каждого status
`available|unavailable|unknown`, provider/backend, evidence kind и reason. `--version`
подтверждает installation, а не auth/inference. Live provider probe выполняется только
отдельным явным действием контроллера. Hermes не получает local_browser автоматически.
Чтение/редактирование JS через terminal не означает встроенную browser capability.

Admission запускается до execution worker/model call; отдельный вызов planner этим не объявляется
бесплатным или tool-ready. Unknown нужной способности блокирует strict
задачу. Candidate route — рекомендация, без скрытой смены профиля. Legacy UI routing сохраняется.
Решение сохраняется как metadata, не включает endpoints, credentials или raw tool payloads.

CLI: `vanguard capabilities --profile NAME --json`; MCP: `vanguard_capabilities`.
Read-only prepare: `vanguard_prepare_task(..., mode="audit")` и
`vanguard plan --mode audit ...`. Audit возвращает `execution_allowed=false`,
`snapshot_id`, HEAD/fingerprint; не допускает run через write workflow. Он не обещает
неизменность читаемой ОС при конкурентной записи: drift означает stale/blocker.
Fingerprint исключает ignored/private files; неожиданные links/reparse points — blocker.
Произвольные credentials и весь home не сканируются. Legacy default mode=`write`.

### Результаты и evidence (M2)

Новый локальный `outcomes.json` version=1 содержит run/task/attempt, criterion/outcome ID,
expected/observed safe summary, verdict `pass|fail|unknown|blocked`, candidate revision,
observer `controller|worker`, artifact pointers. Worker может сохранить observation, но
controller verdict создаётся только обычным кодом после checks и проверки binding.

Artifact pointer: repository/run-relative POSIX path внутри run `artifacts/`, media_type,
sha256, size, collector kind. Отвергать traversal, absolute paths, symlink/reparse,
несовпадающий digest, missing file, stale attempt/revision и oversized artifact (>10 MiB
по умолчанию). Только явно собранные очищенные данные; не stdout целиком, не auth state.
`evaluation` получает links на такие pointers; существующий metadata contract сохраняется
через версионированное расширение, old manifests читаются без выдуманных outcomes.

CLI: `vanguard outcomes RUN_DIR --json`, `vanguard scorecard RUN_DIR --json`.
Scorecard отделяет worker/checks/Git/fingerprint/queue/controller durations, не складывает
перекрывающиеся spans как wall time. Human correction time — nullable ручное наблюдение,
а не вывод из паузы. Модель/профиль фиксируются как сообщённые runtime, цена — только при
источнике стоимости; отсутствие billing никогда не означает 0.

### UI и жизненный цикл приложения (M3)

`app_runtime` запускает argv без shell из назначенного worktree, выделяет одно loopback
origin, ждёт readiness ≤15 секунд, хранит owned PID/start identity и останавливает только
свои процессы. Конфликт порта и чужой PID — blocker. Тестовый web app использует Python
stdlib HTTP и отдельный settings store под temporary/run directory.

Существующий `browser_batch` расширяется opt-in bounded viewport/keyboard/PNG artifact
действиями. Defaults, лимиты batch, single origin, запрет WebSockets/downloads/popups и
service workers сохраняются. Новые возможности не включают произвольный JS eval в MCP.
Внешний E2E controller test может использовать Playwright напрямую с тем же origin policy.

UI acceptance runner выдаёт outcomes и PNG/trace-on-failure. Baseline имеет fingerprint
OS/Edge/browser/fonts/viewport/DPR/locale/timezone/reduced motion; несовместимость —
baseline_missing/mismatch, не pass. Обновление golden файлов — отдельный review diff.
Для нового дизайна pixel match не считается оценкой качества; rubric проверяет контроллер.
Axe проверяет автоматически обнаружимые проблемы; keyboard/focus и наблюдаемое поведение
проверяются отдельно, полного WCAG-соответствия не заявлять.

Project-local test toolchain: `@playwright/test@1.65.1`,
`@axe-core/playwright@4.11.0`, registry `https://registry.npmjs.org`,
destination `.vanguard/toolchains/harness-outcomes-2026/ui/`. Версии read-only проверены
через npm view 2026-12-01; существующий fast-browser использует playwright-core 1.65.1.
Контроллер создаёт lockfile и устанавливает с `--ignore-scripts` до M3; workers ничего
не скачивают и не устанавливают. Playwright browser download отключён; используется
установленный Edge. Версии/lock hash входят в gate evidence. Недоступность пакетов — blocker.
Метаданные версий доступны в официальном [npm registry для Playwright](https://registry.npmjs.org/@playwright/test)
и [axe](https://registry.npmjs.org/@axe-core/playwright); фактическая проверка выполнена npm view.

### Настройка приложений (M4)

`app_transactions`: inspect/plan/apply/verify/reconcile/rollback. В журнале только safe
структурированные значения тестовой настройки, operation ID, adapter/app/version, target
identity, before/after hashes и статусы `planned|applied|verified|unknown|rolled_back|conflict`.
Intent durable до side effect. Один active transaction на target. Для повторного operation
ID сначала read-back; состояние после timeout не угадывается.

Первый adapter — `vscode-settings` для **одноразового** `--user-data-dir` и отдельного
`--extensions-dir` под run directory. Только `User/settings.json`, только integer
`editor.tabSize` в диапазоне 1..8; JSONC/неизвестный формат, живой основной профиль и
внешний путь отклоняются. Предусловие записи — ожидаемый before hash; atomic replace.
Rollback сравнивает текущее состояние с применённым after и не перезаписывает чужие правки.

CLI: `vanguard app-config inspect|apply|verify|reconcile|rollback ... --adapter vscode-settings`.
Никаких arbitrary shell actions в adapter payload. Процесс Code.exe запускает контроллер
или app_runtime по точному resolved executable; не .cmd shell-wrapper. Установка расширений,
вход в аккаунт и использование основного профиля не входят в пилот.
На текущем ПК обнаружен VS Code 1.148.0, но перед live gate executable/version проверяются снова.

Файловый read-back — автоматическая часть; подтверждение effective editor settings в UI
после перезапуска — отдельный controller CUA gate. Если этого инструмента нет, milestone
остаётся `blocked-live`, без заявления поддержки native UI.

### Handoff и deadline (M5)

Handoff version=1 содержит goal/spec hash, task/attempt, criteria statuses, exact last
verified revision, bounded changed artifact IDs, blocker codes, next_action, capabilities
и continuation kind `native_session|fresh_invocation|local_checkpoint`. Максимум 16 KiB;
полная стенограмма и секреты исключены. Opaque CLI получает concise context, provenance
проверяется при чтении; stale summary не переопределяет текущие файлы/spec.

Whole-run `run_budget_seconds` и `cancellation_grace_seconds` — optional opt-in поля control_plane.
Бюджет включает ожидание lease, workers и checks; хранится абсолютная expiration UTC вместе
с монотонным остатком активного процесса. Перезапуск не выдаёт новый бюджет. Обратный сдвиг
часов/неоднозначность не увеличивает остаток: blocker. Значения по умолчанию legacy unchanged.
После expiration stop admission, cancel owned processes, сохранить checkpoint; grace=5 секунд
в пилоте. Проверки/Git critical section завершаются безопасно или сохраняют reconciliation
blocker, не получают ложный complete. Unknown external side effect не повторяется.

### Измерения и оптимизация (M6)

Каталог из 12 случаев: `examples/harness-outcomes-2026/scenarios.json`.
Baseline и candidate используют одинаковые начальные артефакты, task prompts, env fingerprint
и controller graders. Frozen target fixtures готовятся контроллером одинаково для обоих вариантов;
baseline harness не обязан поддерживать новые outcomes API — внешний grader нормализует результаты.
Исходный harness snapshot сохраняется на G0 до реализации. Три повторения каждого варианта — 72 live task executions; сначала
один baseline sweep для оценки стоимости, полный live benchmark только после подключения Luna.
Fixtures, synthetic subprocesses, browser interaction и live model runs имеют разные labels.

Dedup identical checks допускается только в одной acceptance/integration phase на одной
immutable candidate revision, одинаковых cwd, argv, env/toolchain fingerprint и oracle version.
Только явно `deduplicable=true`; side-effectful checks и проверки с неизвестным env не reuse.
При любой mutation reuse инвалидируется и приёмка блокируется. Между merges/revisions cache
нет. Full/final suite и все уникальные checks сохраняются. Сначала instrumentation baseline.
Изменение default policy допускается только если одинаковые результаты/негативные проверки
сохранены и на duplicate-heavy deterministic pilot check wall time сокращается ≥20%.
Если порог не достигнут, оптимизация остаётся выключенной; baseline/report всё равно доставляются.

Сравнение role/profile routing и workers=1/2 — эксперимент на явно выбранных профилях, без
изменения default и без обещания выигрыша. Unknown usage/cost сохраняются. p95 на малой выборке
помечается exploratory. Нельзя объявить улучшение LLM по offline fixture.

## Выполнение дешёвой моделью и роль контроллера

Точное имя Luna/provider выбирает пользователь при подключении; `harness.toml` сейчас не
меняется. Один worker, один task, до 900 секунд/24 turns и двух попыток; вторая попытка только
после диагностики. В сегодняшних планах эти числа — execution hints, а не обещание enforcement
неподдерживаемых полей. Контроллер перед стартом проверяет реальные caps выбранного adapter.
После M1 строгий контракт бюджеты проверяет, после M5 runtime ограничивает весь run.

Worker читает только task prompt, нужные фрагменты spec и перечисленные inputs, ведёт RED/GREEN
по наблюдаемому поведению, не меняет критерии/планы/golden файлы, не коммитит. Чистый import error,
отсутствующий test file/символ или setup failure не считаются RED. Тесты новой функции создаются
в task; `checks` относятся к его ожидаемому результату и до реализации могут ещё не существовать.
Сейчас выполнена только валидация контрактов и связей плана, а не будущих checks.

Контроллер владеет worktree/base, commit/integration/recovery, независимым rerun и holdout
проверками из acceptance документа. Отчёт worker и его exit=0 сами по себе ничего не принимают.
При scope/interface conflict, неоднозначном состоянии, unavailable tool или исчерпании бюджета
worker сохраняет handoff и останавливается. Увеличение scope требует review контроллера.

Подготовка source baseline — отдельный controller gate до M1: зафиксировать visible working-tree
snapshot, согласовать включаемые незакоммиченные правки, получить clean execution checkout без
stash/reset/commit основной рабочей копии. Snapshot в planning bundle идентифицирует исходное
состояние; он не разрешает молча включить все чужие правки. Если source snapshot изменился,
переоценить затронутые tasks и обновить manifest перед run. Текущий план не является MCP job ID.

## Приёмка и handoff

Нормативный сценарий проверки: `docs/harness-outcomes-2026-acceptance.md`.
Все milestones — сначала task checks, затем controller checks/diff review, затем milestone gate.
После последнего gate выполняются общие pytest, ruff, demo и real UI/app сценарии. Evidence
каждого запуска остаётся в `.vanguard/runs/<id>/`. Push/PR/deploy и promotion в shared KB в этот
план не входят. Для продолжения читать bundle README, planning-status.json и последний run state.
