# Vanguard

## Цели в оболочках

> Research fork: branch `research/0.12-hardening` carries configuration,
> packaging, Windows and approval-gate fixes on top of 0.11.0.
> See [docs/HARDENING.md](docs/HARDENING.md) for the change list and the
> remaining risks.

Vanguard сохраняет цели независимо от клиента. Подключение проектных обработчиков
Codex, OpenCode и Pi описано в [инструкции](docs/CLIENT-CONNECTIONS.md#автоматические-цели).
Ограничения и продолжение описаны в [спецификации](docs/specs/goal-lifecycle.md).

Vanguard — локальная платформа управления агентной разработкой. Она помогает доводить длительные
задачи до проверенного результата, сохраняя спецификацию, состояние работы и результаты проверок.
Подключите её к существующему агентному клиенту и продолжайте работу из нового чата после паузы.

## Когда использовать

Vanguard полезен, когда работа занимает несколько этапов или сессий, требует отдельных проверок
и понятного результата для review. Для короткой правки в одном чате дополнительный контроллер
может быть лишним.

Клиент предоставляет диалог и разрешения. Vanguard хранит план и зависимости, запускает
исполнителей, проверяет изменения и сохраняет состояние для продолжения. Для исполнения можно
использовать настроенный профиль модели или агентного CLI.

## Быстрый старт на Windows

Нужны Git и `uv` в PATH. Установите Vanguard из его папки

```powershell
.\tools\bootstrap.ps1
```

Запустите `Connect Vanguard to Client.cmd` и выберите уже установленный Codex, OpenCode или Pi.
Подключение настраивает MCP и skill выбранного клиента. Перезапустите клиент, откройте Git-проект
и опишите результат. Проверить подключение можно командой `vanguard connect check opencode`,
подставив имя своего клиента.

Профиль клиента и профиль исполнителя могут различаться. Для OpenCode Vanguard выбирает
`opencode` по умолчанию. В остальных случаях используется `default_profile` из конфигурации
Vanguard, который нужно настроить под доступный backend. Подробности и ограничения см.
[в инструкции подключения](docs/CLIENT-CONNECTIONS.md) и [профилях](docs/PROVIDER-PROFILES.md).

Для глобального автоматического выбора Vanguard в Codex из этого checkout выполните
`.venv/Scripts/python.exe -m vanguard.cli connect codex --auto-route` и перезапустите Codex.
Это добавляет правила маршрутизации в пользовательский `AGENTS.md`. Обычные запросы можно
писать без `@vg`. Подробности и ограничения описаны в [подключении Codex](docs/CLIENT-CONNECTIONS.md).
Спросите «Покажи возможности Vanguard» для списка навыков и входов MCP через
`vanguard_workflows`.

## Формализация требований

Новый запрос проверяется до планирования. При существенном пробеле Vanguard задаёт вопросы и
сохраняет уже принятые ответы. Готовность требований и разрешение на запуск проверяются отдельно.
Уточнения доступны через меню, Desktop, MCP и CLI. Для скриптов есть локальная проверка без модели
и без создания задания. Пример для PowerShell в этом репозитории

```powershell
.venv/Scripts/python.exe -X utf8 -m vanguard formalize --request-file research/prompt-intake/notes/example.txt
```

[Интерактивная карта и форма](research/prompt-intake/architecture.html) ·
[Правила диалога](research/prompt-intake/formalizer.md) ·
[Контракт CLI, MCP и примеры](docs/specs/requirements-formalizer-ru.md)

## История сессий AgentOS

Найдите прошлую сессию из Harness, Codex, OpenCode или Pi: `vanguard sessions search --client all --query migration`.
Поиск по метаданным может охватывать другие проекты; поиск текста требует явного `--content` и
`--repo` текущего Git-проекта. Импорт показывает неизменяемый preview и просит ввести одноразовый
код подтверждения; он создаёт только новый план Harness и никогда не запускает его автоматически.
MCP предоставляет поиск и preview, но импорт остаётся интерактивной CLI-командой.

```text
vanguard sessions import --client opencode --id opencode:SESSION_ID --repo . --task "Продолжить работу"
```

## Vanguard AI Analyzer

Проверьте статические свидетельства о переносимости, проверках, восстановлении и границах
безопасности проекта:

```text
vanguard analyze --repo .
vanguard analyze --repo . --format json
```

Анализатор читает только ограниченный allowlist файлов, работает локально без модели, не запускает
проект и не выдаёт общий рейтинг. Статус показывает найденное свидетельство, а не качество модели,
сертификацию или готовность продукта. Лимиты и неполное сканирование отражаются в отчёте.
После переподключения MCP в Codex доступен инструмент `vanguard_analyze_project`. Попросите
«Запусти Vanguard AI Analyzer для этого проекта» и получите отчёт в чате.

## Жизненный цикл разработки

Запрос проходит через спецификацию, дизайн/прототип когда это полезно, декомпозицию на небольшие
задачи с зависимостями, выполнение в отдельных Git worktree, проверку, интеграцию, обзор diff и
checkpoint для следующего этапа. Один исполнитель начинает с малого изолированного результата;
параллельными становятся только независимые задачи с разными путями владения.

Планы и состояние запуска хранятся под `.vanguard/jobs/<id>/` и `.vanguard/runs/<id>/`. Их не нужно
вручную пересказывать новому чату: следующий клиент читает task ID и сохраняет прогресс. Для
очистки сборок и старых рабочих деревьев см. [правила очистки](docs/RUN-CLEANUP.md).
Для длительного исследования создаётся `research/<slug>/` в Git-проекте: charter, протокол, источники,
атомарные claims с ссылками на evidence, синтез и следующая задача. Проверенные общие выводы
попадают в отдельную Knowledge Base только после review.

Если несколько чатов работают с одним проектом, Vanguard автоматически координирует literal
`paths`: непересекающиеся планы идут параллельно, пересекающиеся ждут project lease. Состояние
очереди видно через `vanguard_task_status` и `vanguard_coordination_status`; worktree остаётся
рабочей изоляцией, но не OS-песочницей. Подробности: [multi-chat coordination](docs/specs/multi-chat-coordination.md).

## Архитектура и границы

- **Чаты/редакторы:** Codex, OpenCode и другие клиенты дают диалог, доступ к проекту, голос и
  пользовательские разрешения.
- **Точки входа:** локальный stdio MCP-сервер, CLI и portable Agent Skill
  `.agents/skills/vanguard-orchestrator/`. Vanguard не требует отдельной графической оболочки.
- **Оркестратор:** сохраняет постановку, спецификацию, риск, DAG, worker state, журналы,
  verification evidence и безопасное продолжение после контекстного окна или завершения процесса.
- **Исполнители:** Codex CLI с ChatGPT-входом, LM Studio/Qwen и Hermes доступны как конфигурируемые
  профили. Meta API не используется в runtime.
- **Память:** знания проекта остаются в Git; SQLite локально изолирует короткие проверенные факты;
  общая база получает лишь явно одобренные предложения. Self-evolution создаёт review-предложения
  на повторяющихся сигналах и не переписывает доверенные skills автоматически.
- **Безопасность:** MCP работает локально через stdio; планы хешируются и перепроверяются; task ID и
  пути проверяются; Codex/OpenCode просят подтвердить запуск/продолжение. Git worktree изолирует
  рабочую копию, но не является OS-песочницей.

Подробная схема и роли модулей: [System Design](docs/ARCHITECTURE.md). Аудит установленных
компонентов и проверки: [INSTALLATION.md](docs/INSTALLATION.md).

## CLI-Anything

Для поиска и применения agent-native CLI из каталога CLI-Anything используйте `vanguard anything`.
CLI-Hub и выбранные инструменты хранятся в отдельном окружении текущего Git-проекта; доступен также
upstream skill для создания новых CLI harness. Подробно: [CLI-Anything integration](docs/CLI-ANYTHING.md).

## Генерация документов

Команда `vanguard document` создаёт Markdown, LaTeX, PDF и DOCX. Для рукописного оформления
можно оцифровать буквы и сочетания в SVG и собрать страницы с вариациями.
Формат входных данных и команды описаны в [инструкции](docs/DOCUMENT-GENERATION.md).

## Профили моделей

CLI и Desktop по умолчанию используют настраиваемый профиль `openai_compatible`.
MCP из OpenCode выбирает профиль `opencode`. Codex и Hermes доступны по явному выбору.
Адреса, модели и имена переменных окружения задаются в [harness.toml](harness.toml).
Примеры настройки и ограничения описаны в [руководстве по провайдерам](docs/PROVIDER-PROFILES.md).

Профиль `codex_luna_max` допускает до двух ремонтных проходов при ошибках контроллерных проверок.
Каждый проход получает свежую ограниченную диагностику, после чего контроллер повторяет весь набор
checks. При успешной первой проверке дополнительных обращений нет. Лимит задаёт
`verified_repair_attempts` в профиле. Для проверки работающего локального веб-интерфейса планировщик
может назначить Codex задаче skill `vanguard-fast-browser`. Для этого нужны установленная интеграция,
Node.js и браузерные зависимости. См. [проверяемую доработку](docs/specs/verified-reasoning.md).

Для `codex_luna_max` один вызов worker может длиться до 1800 секунд. Встроенный локальный worker
использует до 12 контекстных окон за вызов по умолчанию и сохраняет контрольные точки для продолжения.
Лимиты задаются через `worker_timeout` и `continuation.max_sessions` в конфигурации.

CLI, MCP, терминальное меню и Desktop используют общий планировщик. За один вызов модели он
классифицирует задачи с учётом backend выбранного профиля и установленного каталога skills и
инструментов. Vanguard проверяет маршруты до запуска исполнителей. Существующие планы v1 без
классификации поддерживаются. [Контракт классификации](docs/specs/task-classification.md).

При продолжении Vanguard использует сохранённую конфигурацию исполнителя. Для старого запуска без
восстанавливаемого профиля укажите `vanguard resume <папка-запуска> --profile <имя>` или выберите
профиль по запросу лаунчера.

## Evidence и отладка

Контроллер сохраняет метаданные попыток в `evaluation/<task>/<attempt>.json`: Git-снимки,
фазы, статусы, длительности и очищенные ссылки. Worker не может объявить свою проверку
пройденной; acceptance и integration повторяются контроллером. Для диагностики используйте:

```text
vanguard evidence <папка-запуска>
vanguard evidence-replay <папка-запуска> git-diff-check
```

Replay запускает только встроенную read-only Git-проверку и не является вердиктом приёмки.
Сырые промпты, стенограммы и stdout worker в этот манифест не попадают. Полный контракт и
ограничения: [docs/specs/agent-evaluation.md](docs/specs/agent-evaluation.md) и
[agent-evaluation-acceptance.md](docs/specs/agent-evaluation-acceptance.md).

Для единого компактного handoff запустите `vanguard release-status <папка-запуска>`;
MCP-клиентам доступен `vanguard_release_status`. Отчёт объединяет сохранённый worker profile,
известные capabilities, deadline, проверяемые outcomes, scorecard, handoffs и отдельные статусы
controller gates. Команда не выносит release verdict. Требования и точные команды независимой
приёмки описаны в [Harness Outcomes](docs/HARNESS-OUTCOMES.md).

## Подключить другой клиент

```text
vanguard connect opencode
```

Другой MCP-клиент можно настроить на запуск `<python из окружения Vanguard> -m vanguard.mcp_server`.
Установите ему portable skill и настройте подтверждение для запуска/продолжения задач.
Интерфейсы, расположения конфигов и текущие ограничения есть в
[docs/CLIENT-CONNECTIONS.md](docs/CLIENT-CONNECTIONS.md).

## Исследования и разработки

- `vanguard reconcile <run-dir>` — сверка локальных артефактов и integration HEAD перед
  восстановлением остановленного запуска. [Интерпретация отчёта и restore drill](docs/CONTROL-PLANE.md#reconcile-before-recovery).
- [System Design](docs/ARCHITECTURE.md) — модули, хранение и восстановление.
- [Возможности harness](docs/HARNESS-CAPABILITIES.md) — журналы, уточнения, память и мониторинг.
- [Software lifecycle](docs/SOFTWARE-LIFECYCLE.md) — от discovery до поддержки.
- [Workflow](docs/WORKFLOW.md) — SDD, TDD, декомпозиция и приёмка.
- [Git for agents](docs/GIT-FOR-AGENTS.md) — worktree, ownership, evidence, recovery и remote gates.
- [Long-running research](docs/LONG-RUNNING-RESEARCH.md) — durable evidence и открытые вопросы.
- [Harness research](docs/RESEARCH.md) — источники и основания инженерных решений.
- [Self-evolving learning](docs/specs/self-evolving-learning.md) — обучение только после review.
- [UI/UX skills](docs/UI-UX-SKILLS.md) — ограниченные task-scoped навыки продукта и интерфейсов.
- [Skills ecosystem](docs/SKILLS.md) — каталог, проверка и установка навыков для Codex и других клиентов.
- `research/` — долговечные исследования и источники по версиям.
- `.agents/skills/` — установленные переносимые навыки; загружать только применимые к задаче.
- [High-extension-loop demo](examples/high-extension-loop-demo/README.md) — живой Codex CLI run
  через пять проверяемых задач, с исходниками, evidence и локальным release review.
- `legacy/` — сохранённый исходный Local Agent Harness.

Опциональное прежнее окно Vanguard доступно через `Start Vanguard Desktop.cmd`. Оно не является
основным интерфейсом и не нужно для работы через Codex.

## Пример продолжения после паузы

Из папки Vanguard запустите демонстрацию с заранее заданным исполнителем без модели

```powershell
.\.venv\Scripts\python.exe tools/demo.py --pause-after-first
```

После первого принятого этапа демонстрация выдаст `status: paused` и `run_dir`. Код выхода 75
означает ожидаемую паузу. Подставьте напечатанный путь в следующую команду

```powershell
.\.venv\Scripts\python.exe tools/demo.py --resume "<run_dir>"
```

Ожидается `status: complete`, оба этапа имеют статус `merged`. В отчёте указан путь к
integration worktree с итоговым кодом. Пример проверяет механизм продолжения и приёмки без вызова
LLM. Для живой задачи используйте статус и продолжение из клиента или `vanguard resume <run_dir>`
с сохранённым профилем.

В подключённом клиенте попробуйте запрос «Добавь экспорт отчёта в CSV, покрой его тестами и
проверь интеграцию. Сохрани результаты каждого этапа». После паузы откройте новый чат в том же
проекте и попросите продолжить сохранённую задачу.

## Установка дополнительных компонентов

Обычная установка не скачивает Hermes, Ouroboros или standalone Codex. Подключение клиента также
их не устанавливает. Выбирайте дополнительные компоненты явно

```powershell
.\tools\bootstrap.ps1 -WithHermes
.\tools\bootstrap.ps1 -WithOuroboros
.\tools\bootstrap.ps1 -WithCodex
```

Hermes — дополнительный исполнитель. Ouroboros — экспериментальный альтернативный workflow
через отдельный MCP-конфиг. Standalone Codex нужен только для соответствующего профиля.
Авторизацию провайдеров выполняют отдельно. Для разработки используйте `-Dev`, для голосового
ввода `-WithVoice`, для Honcho `-WithHoncho`. Старый `-WithAgents` сохраняет прежний полный набор.
`-WhatIf` показывает команды установки без их запуска.
