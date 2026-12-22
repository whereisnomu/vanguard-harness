# Приёмка реализации: проверяемые результаты Vanguard

Статус: **протокол будущей проверки**, 2026-12-01. Описанные новые test files и CLI/tools
должны быть созданы задачами соответствующих milestones; сейчас их поведение не проверялось.
Ссылка на спецификацию: `docs/specs/harness-outcomes-2026.md`, AC-01..AC-16.

## Кто принимает

Luna worker выполняет одну задачу и её tests. Внешний контроллер повторяет команды на exact
candidate revision, проверяет literal scope, diff и критерии. Holdout fixtures создаются
контроллером после worker handoff в своей temporary copy и не входят в writable paths worker.
Reviewer — контроллер текущего чата после будущего исполнения; самооценка того же worker
не заменяет эту роль. Общий доступ к диску не является защитой от злонамеренного worker.

Worker не меняет этот протокол, планы, scenario catalogue, ожидаемые verdicts и visual goldens.
Изменение oracle — отдельный review с причиной; исправлять ожидаемый результат ради GREEN нельзя.

## Статусы gates

- `passed`: все обязательные проверки исполнились и есть evidence.
- `failed`: получено наблюдаемое несоответствие.
- `blocked`: не хватает prerequisite, инструмента, auth, разрешённого target или однозначного state.
- `not_run`: проверка ещё не запускалась.
- `not_applicable`: только для явно необязательного пункта с причиной; не для required live gate.

Ноль собранных tests, skips live scenarios, fixture вместо live backend, import/setup error,
непроверенная картинка и worker exit=0 не могут дать `passed` milestone. Планирование сейчас
имеет статус prepared; все implementation/live gates — not_run.

## G0: подготовка исполнения контроллером

1. Прочитать bundle README, spec, ADR, plans и `source-snapshot.json`; сравнить текущий исходный
   код с snapshot. При drift сделать impact review, не исполнять устаревшие file assumptions.
2. Пользователь подключает точный Luna profile/provider. Контроллер различает installation,
   auth и успешный малый model call; сохраняет только safe model/adapter/version/usage metadata.
   На этом этапе не менять default профили автоматически. Provider fallback отсутствует.
3. Зафиксировать porcelain-v2 -z status, HEAD/OID, worktree registry и список включаемых правок.
   Получить clean execution checkout с выбранным snapshot. Не stash/reset/commit основной
   рабочей копии. Перенос незакоммиченных изменений требует явного решения о составе baseline.
4. Перенести туда этот planning bundle как фиксированный input. Контроллер владеет baseline
   commit и hashes; сохранить baseline harness snapshot для будущего paired benchmark, затем
   назначить первый JSON-план и отдельный run directory.
5. Проверить выбранный adapter и команды текущего CLI. Стартовать workers=1, max-turns=24,
   configured worker timeout=900s. Эти caps не выдавать за whole-run deadline до M5.
6. Выполнить исходный pytest/ruff/demo. Уже существующий отказ фиксируется как baseline issue;
   не приписывать его новой задаче и не исключать молча из финальной проверки.

G0 нужен перед записью implementation. Подготовка текущего плана его не проходит и ничего
не коммитит. Пример последующего запуска, только после G0:

```powershell
.venv/Scripts/vanguard.exe validate examples/harness-outcomes-2026/plans/m1-readiness.json
.venv/Scripts/vanguard.exe run examples/harness-outcomes-2026/plans/m1-readiness.json --repo C:/approved/clean-checkout --profile EXACT_CONNECTED_LUNA_PROFILE --workers 1 --max-turns 24 --progress
```

`EXACT_CONNECTED_LUNA_PROFILE` — намеренно незаполненный параметр будущего подключения, а не
существующий профиль. Следующие планы запускаются от проверенной integration предыдущего,
не повторно от старого HEAD. Контроллер сохраняет реальные run IDs и пути в handoff.

Самообновление harness требует отдельного внимания: уже запущенный процесс использует старые
импортированные модули. Между milestones запускать новый controller process из проверенного
integration source, зафиксировать `vanguard.__file__`/source hash и реальный Python executable.
Переиспользовать Python установленного checkout можно через absolute path; PYTHONPATH указывает
на `<accepted-integration>/src`. Нельзя случайно запустить editable install из основной старой
рабочей копии. Существующий CLI определяет tools/skills root по parent выбранного config:
для bootstrap использовать `--config <installed-checkout>/harness.toml`, сохранив прежний root
для `.tools`, `.agents/skills` и `.vanguard`. Не класть config в случайный каталог и не считать,
что cwd меняет editable import. Hash config/profile фиксируется при подключении пользователя;
в ходе этой подготовки основной harness.toml не меняется. UI toolchain передавать helpers по
absolute `--toolchain-root`, artifacts — по absolute run-root. Фактические run IDs из нового
process — источник состояния. Это часть G0 и перехода каждого milestone.

## G1: качество планирования и готовность (AC-01..03)

- Legacy v1 без новых полей проходит прежние tests. Strict plan без required outcome binding,
  с неизвестной capability или invalid check index отклоняется содержательной ошибкой.
- Для effective Hermes route с requires=local_browser контроллер подставляет worker/model spy:
  blocker наблюдаем, spy calls=0. С files+terminal задача проходит admission. Никакой вызов
  Codex/provider fallback не происходит. Installation-only evidence не превращается в auth-ready.
- Dirty fixture включает staged, unstaged, untracked файл и имя с пробелом/Unicode. Audit prepare
  succeeds, `execution_allowed=false`; bytes файлов, index tree, HEAD и refs совпадают до/после.
  Изменение файла после snapshot делает результат stale. Обычный write prepare по-прежнему rejects.
- Holdout: required capability задана через role route, отличающийся от default; проверяется
  именно effective route. Reparse-point escape и private/ignored file не читаются.

## G2: outcomes и scorecard (AC-04..06)

- На маленьком strict plan controller получает один pass и один intentionally failing outcome.
  Общий success возможен только при pass всех required outcomes; optional fail виден отдельно.
- Подмена observer=worker не создаёт controller pass. Missing, stale revision, wrong attempt,
  wrong digest, `../`, absolute path, symlink/reparse и artifact >10 MiB отклоняются.
- Старый evaluation manifest читается с outcomes=unknown, а не с вымышленным pass. Новые links
  показывают exact candidate/build revision и проверенный local artifact.
- Scorecard одного failed+retried task считает две attempts и один accepted outcome; resume
  не удваивает usage или durations. Перекрывающиеся spans не удваивают wall time.
  Missing usage/cost/human correction — null/unknown. Никаких prompts/credentials в metadata.
- Holdout: изменён artifact после фиксации verdict; повторная проверка не подтверждает pass.

## G3: реальный локальный UI (AC-07..09)

Контроллер до milestone подготавливает local test toolchain из exact manifest bundle:
`@playwright/test@1.65.1`, `@axe-core/playwright@4.11.0`, npm registry;
destination `.vanguard/toolchains/harness-outcomes-2026/ui/`. Создать package-lock,
зафиксировать его hash, установить `--ignore-scripts`; `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1`.
Только контроллер делает bootstrap. Worker использует уже доступные зависимости.

Запуск fixture app из worktree: readiness ≤15s, отдельный loopback port, disposable store,
только owned PID tree. Конфликт порта и чужой PID не убиваются. Startup failure выдаёт blocker.
На clean shutdown и timeout owned сервер/Edge завершаются; основной браузер не затронут.

Проверить при 1280×800 и 390×844, DPR=1, locale=ru-RU, timezone=Europe/Moscow,
reduced-motion=reduce. OS/Edge/fonts/version записать. Окружение не совпадает с golden —
baseline_mismatch, требуется controller review, auto-update запрещён.

1. Значение `theme=light` изменить на `dark`, сохранить, reload, остановить/запустить app,
   прочитать persisted store независимым кодом: dark. Связать PNG/DOM/outcomes с criterion.
2. Инъекция 503 при сохранении: видимая ошибка, состояние store прежнее, последующий успешный
   save работает без дублирования; loading observable, controls и focus восстанавливаются.
3. Только клавиатурой пройти форму, изменить значение и сохранить; focus виден/предсказуем.
4. Holdout: вставить overflow/layout defect и убрать keyboard focus из temporary copy. Обе
   поломки ловятся; negative run сохраняет fail evidence. Axe findings учитываются отдельно.
5. Loopback deny tests: второй port, popup, download, service worker и WebSocket остаются denied.
   PNG artifact action не открывает произвольное filesystem write и не добавляет JS eval.

Новый `tools/check_ui_outcomes.py --require-live` обязан завершиться ненулевым кодом при
недоступном Edge/toolchain/сценарии, а не skip-success. Trace собирать по отказу и очищать.
Visual baseline генерирует и утверждает контроллер после осмотра, не Luna worker.

## G4: VS Code и восстановление настройки (AC-10..11)

Использовать installed Code.exe, повторно проверить version. Создать только под run directory
одноразовые `user-data/`, `extensions/` и test.txt; не входить в аккаунт и не ставить расширения.
Изначальный JSON `{"editor.tabSize":2,"editor.detectIndentation":false}`. Второй ключ задаёт
контроллер seed; adapter имеет право менять только tabSize и сохраняет остальные значения
по определённому canonical JSON contract, не удаляет чужие keys.

1. inspect: tabSize=2; сохранить before hash/backup. Intent operation ID durable до apply.
2. apply=4; controller verify считывает file independently; повтор того же operation ID не
   создаёт вторую запись/новое изменение. Переоткрыть disposable VS Code.
3. Контроллер через CUA проверяет effective indentation setting открытого test.txt: Spaces:4
   либо эквивалентное наблюдение Settings UI. Сохранить screenshot и safe UI observation.
   File read-back без этой проверки — частичный результат, native gate blocked.
4. rollback→2; переоткрыть и проверить UI/file state. Убедиться, что основной профиль не менялся.
5. Holdout: после apply внешний тест меняет tabSize=8. Rollback возвращает conflict и не пишет 2.
6. Holdout: interrupt после write до result; reconcile видит after и завершает verify без
   повторной записи. Unknown state требует осмотра, не blind retry. Main profile path,
   outside path, link и JSONC input отклоняются.

Helper `tools/check_vscode_outcomes.py` автоматизирует disposable setup/read-back/reopen/cleanup,
но UI verdict поставляет контроллер. При недоступном CUA это записывается как blocked-live.
Не завершать/не закрывать чужие Code.exe instances по одному имени процесса.

## G5: handoff и deadline (AC-12..14)

- Убийство local worker после checkpoint сохраняет attempt/worktree; resume не повторяет
  принятые tasks. Для opaque CLI новый вызов обозначен fresh_invocation, включая model/version.
- Handoff включает последний verified candidate и непрошедший criterion; stale/oversized
  summary отвергается. Canary secret отсутствует в новом handoff/evidence.
- Synthetic subprocess/looping HTTP worker, check subprocess и lease wait отдельно получают
  run budget=2s/grace=5s. После deadline нет нового dispatch; owned PID tree исчезает не
  позднее deadline+grace+1s tolerance; state/checkpoint записан. Это runtime test, не LLM eval.
- Restart после части бюджета не даёт дополнительные 2s; обратный сдвиг часов не увеличивает
  allowance. Expired resume выдаёт понятный blocker. Legacy run без budget продолжает работать.
- Interrupt во время app operation сохраняет unknown; проверяется reconcile из G4.

## G6: производительность и финальное принятие (AC-06,15..16)

До оптимизации записать duplicate-heavy deterministic baseline: одинаковый DAG, candidate,
toolchain, repeatable checks, durations per phase. После opt-in dedup:

- все уникальные checks исполняются; reuse только той же phase/revision/cwd/argv/env/oracle;
- cross-task mutation/regression и изменения во время check продолжают ловиться;
- side-effectful check без deduplicable=true исполняется каждый раз;
- controller/check wall time уменьшается ≥20% на этом workload при тех же verdicts.
  Если порог не достигнут, оптимизация выключена по умолчанию и отчёт честно фиксирует результат.

Live benchmark: catalogue 12 cases, frozen input hashes/oracles, выбранный пользователем Luna
profile и одни условия. Сначала 12 baseline runs, затем после оценки стоимости полный paired
пилот 12×2×3=72. Accepted candidate не ниже baseline по каждому классу; safety/state-integrity
negative checks проходят все. Остальные quality failures разбираются отдельно. Изменять default
route/concurrency ради красивой цифры нельзя. p95 — exploratory; human minutes nullable.

Финальные команды из integration checkout с Python установленного окружения:

```powershell
$vanguardPython = 'C:/Users/admin/Desktop/projects/vanguard-harness/.venv/Scripts/python.exe'
& $vanguardPython -m pytest -q
& $vanguardPython -m ruff check src tests tools
& $vanguardPython tools/demo.py
```

Путь к интерпретатору повторно проверяется G0; `{python}` в task checks заменяет Vanguard.
У worktree может не быть собственной `.venv`, поэтому относительный `.venv/...` там не предполагается.

Плюс `tools/check_ui_outcomes.py --require-live`, VS Code UI gate, outcomes/evidence validation,
spec/diff review. Непройденный live gate не скрывается общим pytest, который может skip UI.
Отчёт содержит commands/exit/artifact hashes, base/task/integration OIDs, exact backend,
model и toolchain, blockers, rollback switch и решение контроллера.

## Возврат и остановка

Каждый milestone opt-in, legacy defaults сохраняются. Отключение нового режима возвращает
старый запуск; state version downgrade запрещён, вместо него отдельный legacy run.
App rollback — только при matching after state; Git recovery — только контроллер по сохранённым
OID и процедуре GIT-FOR-AGENTS. Конфликт, unknown effect или drift останавливает affected DAG.
Push/PR/deploy и автоматическое изменение trusted instructions не выполняются.
