# Vanguard: аудит UI и прикладных возможностей

Дата: 1 декабря 2026 года. Метод: чтение текущей рабочей копии; официальная web-документация.
Живые приложения, provider readiness и качество модели в этом аудите не проверялись.
Существующие незакоммиченные правки сохранены. Исторический failed run не использован как
доказательство текущего дефекта. Это инженерные рекомендации, а не утверждение, что вся отрасль
уже реализовала перечисленное.

## Наблюдаемая основа

- **Реализовано:** task-scoped skills для UX, frontend и accessibility;
  `docs/UI-UX-SKILLS.md:7`, `src/vanguard/agents.py:855`.
- **Реализовано:** `browser_batch` для доступного DOM локального приложения, 1–16 действий,
  snapshots и явно запрошенные viewport screenshots. `integrations/fast-browser/README.md:13`,
  `integrations/fast-browser/browser.cjs:88`, `integrations/fast-browser/browser.cjs:141`.
- **Реализовано:** controller повторяет executable checks после worker и при integration;
  `src/vanguard/runner.py:440`, `src/vanguard/runner.py:476`.
- **Реализовано:** CLI-Anything catalog и project-local install/launch wrapper с отдельным
  approval guard; `src/vanguard/cli_anything.py:91`, `src/vanguard/cli_anything.py:131`,
  `src/vanguard/cli_anything.py:144`. Это инфраструктура подключения стороннего CLI;
  поддержка конкретного приложения из одного наличия Hub не следует.

## Пробелы и приоритеты

### P0. Проверять конечный пользовательский результат и связывать его с criterion/evidence

Сейчас `goal.success_criteria` — текстовые строки (`src/vanguard/contracts.py:53`), а приёмка
исполняется argv-командами (`src/vanguard/contracts.py:107`). Существующие проектные команды
уже могут выполнять E2E или визуальные проверки. Но нет общего обязательного mapping
`criterion -> scenario -> observation/artifact -> verdict`. В evaluation manifest поле
`artifact_refs` по умолчанию пусто (`src/vanguard/evaluation.py:121`), и спецификация прямо
сохраняет его пустым в текущем срезе (`docs/specs/agent-evaluation.md:43`).

**Рекомендация:** минимальный UI evidence pack: app/build revision, сценарий, expected/observed
state, screenshot/DOM/trace paths и хеши, результат отдельно по критериям. Скриншот сам по себе
не доказывает корректное сохранение данных. Для настройки приложения проверять ещё сохранённое
значение и результат после закрытия/повторного открытия. Нельзя принимать отсутствие evidence
как pass. Модельный visual review — дополнительное мнение, а не замена deterministic checks.

**Пилот:** 3 сценария локальной UI-конфигурации; каждый должен показывать сохранение после reload,
ошибку и восстановление, а также проходить с клавиатуры. 100% критериев имеют artifact pointer;
контролируемая намеренная поломка ловится приёмкой. Результат сравнивать с текущим workflow по
accepted outcomes, времени и числу человеческих исправлений.

### P0. Планировать по реальным способностям worker

Default profile — Hermes (`harness.toml:2`), но browser MCP добавляется только CodexWorker
(`src/vanguard/agents.py:662`). HermesWorker получает `file,terminal`
(`src/vanguard/agents.py:615`); тест явно проверяет, что browser не регистрируется даже при
выбранном skill (`tests/test_fast_browser_routing.py:27`). Планировщик получает текстовое
правило назначать browser только Codex (`src/vanguard/agents.py:846`), однако plan validation
проверяет только синтаксис skills, не связь backend/capabilities (`src/vanguard/contracts.py:103`).

**Рекомендация:** capability preflight до запуска: browser/vision/native UI/API/CLI,
доступность приложения и auth session, выбранный backend, требуемые writable paths. При
несовместимости сохранять понятный blocker или предложенный route; смена provider подчиняется
текущему разрешению пользователя. Наличие CUA у внешнего клиента Codex не означает наличие CUA
у фонового Hermes/Codex CLI worker.

**Пилот:** таблица задач backend x capability: невозможная UI-задача отвергается до платного
model call; совместимая задача доходит до реальной проверки. Не подменять preflight успешным
`--version`: наличие executable не доказывает readiness provider/application.

### P1. Расширять покрытие приложений через узкие адаптеры и проверку побочных эффектов

Fast browser намеренно ограничен одним loopback scheme/host/port; отдельный headed Edge,
downloads и service workers отключены (`integrations/fast-browser/browser.cjs:23`), WebSockets
закрываются (`integrations/fast-browser/browser.cjs:47`), новые окна закрываются (`:48`).
Это полезная граница, но сложные local dev приложения с API на другом port, WebSockets,
service worker или SSO-popup могут не воспроизводить обычный сценарий. Нативный UI и remote
sites явно оставлены visual CUA (`docs/fast-browser-release.md:57`); собственного общего
native UI adapter в `src/vanguard`/`integrations` при целевом поиске не найдено.

**Рекомендация:** task capability manifest с конкретным adapter, app/version/session, допустимыми
origin/action/outputs и проверкой результата. Приоритет маршрутов выбирать по задаче: штатный
API/CLI или connector, семантический DOM/UI Automation, затем visual CUA для недоступных контролов.
Не ослаблять текущий loopback proxy глобально: новый профиль для необходимой и явно разрешённой
app topology. Для конфигурации — read-before/write/read-after, backup и проверяемый rollback;
после сбоя сначала reconcile внешнее состояние, а не повторять необратимое действие вслепую.

**Пилот:** одно уже установленное приложение и его тестовый документ/профиль. Изменить настройку,
переоткрыть, проверить, восстановить исходное значение. Вторая попытка после interruption не
дублирует действие. Измерять успешное достижение postcondition и остаточные ручные шаги.

### P1. Превратить UI skills в исполняемый контур качества

Сегодня screenshot — JPEG quality=55, viewport-only (`integrations/fast-browser/browser.cjs:143`),
полезный для наблюдения, но не baseline визуальной регрессии. В action contract нет viewport
matrix, keyboard action, accessibility audit, console/network trace или screenshot assertions
(`integrations/fast-browser/README.md:15`). Они могут быть реализованы проектными checks, но
не являются встроенным универсальным acceptance contract.

**Рекомендация:** на UI-задачу выбирать небольшой набор состояний и размеров экрана; отдельно
проверять happy/error/loading/empty, клавиатуру/focus и соответствующие проекту accessibility
критерии. Для визуальных regression checks использовать lossless screenshots в фиксированной
среде и review baseline; для новой композиции — rubric и человеческую оценку. Pixel equality
не определяет хороший дизайн. Добавлять console/trace по отказу, а не весь raw трафик в prompt.

**Пилот:** 2 viewport, 3 состояния, воспроизводимый visual baseline, один injected layout defect
и один keyboard/focus defect. Оба обнаруживаются; ложные отказы учитываются отдельно.

## Что не доказывает текущий benchmark

`docs/fast-browser-release.md:29` сообщает 61.7% меньшую задержку browser layer и 80% меньше tool
calls на детерминированной форме. Документ явно исключает startup, inference и интерпретацию
скриншотов (`:30`). Это хорошее доказательство локальной оптимизации round trips, но не доказательство
ускорения всех UI/app задач или роста качества. Следующий benchmark должен измерять полное время до
принятого результата, accepted/attempted, retries, вмешательства человека и сохранение postcondition.

## Проверенные первичные источники

Дата доступа для всех: 2026-12-01. Publication/version date на открытых страницах не установлена.

1. Playwright, **Visual comparisons** — https://playwright.dev/docs/test-snapshots . Locator:
   Introduction; Generating screenshots; warning about rendering environment. Подтверждает наличие
   screenshot assertions и зависимость baseline от окружения. Не доказывает качество дизайна или
   наличие этой возможности внутри Vanguard. Trust: official technical documentation.
2. Playwright, **Accessibility testing** — https://playwright.dev/docs/accessibility-testing . Locator:
   Introduction, disclaimer; Scanning an entire page. Подтверждает программный axe audit и ограничение
   автоматической проверки; необходима комбинация с ручной оценкой. Trust: official documentation.
3. Microsoft, **Using UI Automation for Automated Testing** —
   https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-usefortesting . Locator:
   UI Automation in Clients; Key Properties for Test Automation. Подтверждает семантический доступ
   к desktop controls и ограничения идентификаторов/динамического UI. Не обещает поддержку каждого
   приложения. Trust: platform vendor documentation.

Внешние источники обосновывают технические варианты. Ранжирование P0/P1 и предлагаемая форма
capability/evidence contracts — вывод этого аудита, требующий проверки на пилоте.
