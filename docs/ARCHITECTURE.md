# System Design

Схема ниже учитывает формализацию требований от 20.12.2026. Старый SVG показывает срез 0.9.3.
[Карта входов до и после](../research/prompt-intake/architecture.html) и
[контракт формализатора](specs/requirements-formalizer-ru.md) описывают точные границы.

![Архитектура Vanguard Harness 0.9.3](architecture-vanguard.svg)

Векторная версия: [architecture-vanguard.svg](architecture-vanguard.svg).

```mermaid
flowchart LR
    U[Пользователь] -->|чат или голос| C[Любой клиент<br/>Codex · OpenCode · CLI · другой MCP]
    C --> SK[Portable Agent Skill<br/>vanguard-orchestrator]
    C <-->|локальный stdio MCP| A[client_setup.py · mcp_server.py]
    C -->|терминальный режим| CL[cli.py]
    A --> F
    CL -->|новый запрос| F
    DT[Desktop · голос] --> F
    F[requirements_formalizer.py] -->|вопросы| Q[requirements_intake.py<br/>ответы по ID]
    Q -->|уточнение| F
    F -->|готово| L[launcher.py или CLI plan]
    L --> P[agents.make_plan<br/>Codex · LM Studio · Hermes]
    P --> K[contracts.py<br/>goal · risk · spec · task DAG]
    CL -->|готовый JSON · resume| K
    K --> R[runner.py<br/>resume · checkpoints · gates]
    R --> CP[control_plane.py<br/>run envelope · policy/operation evidence]
    R --> CO[coordination.py<br/>project leases · heartbeat · queue]
    R --> W[Workers<br/>малые задачи · отдельные контексты]
    W -. web-задача .-> FB[Локальный browser_batch MCP]
    FB --> E[Edge · loopback origin]
    W -. web-задача .-> MWG[Modern Web Guidance<br/>выбранный skill]
    W -. app CLI .-> CA[CLI-Anything skill<br/>CLI-Hub · project-local tools]
    W --> G[Task checks · diff · scope]
    G --> I[Интеграция<br/>последовательные gates]
    I --> O[Integration branch<br/>evidence · review]
    R <-->|jobs · runs · checkpoints| D[.vanguard на диске]
    F -->|research init| RE[research/&lt;slug&gt;<br/>в Git-проекте]
    A -->|status · validate| RE
    C -->|актуальные источники| RE
    RE --> RV[Provenance validation]
    RV -->|review человеком| KB[Отдельная общая Knowledge Base]
    I --> M[SQLite<br/>короткая память проекта]
    M -. проверенный экспорт, явный flush .-> H[Honcho, opt-in]
    H -. ранжированные идентификаторы .-> M
    R --> LR[learning.py<br/>повторные сигналы]
    LR --> LP[Review proposal]
    LP -->|approve человеком| M
    W -. scoped .-> SK
    X[Ouroboros MCP<br/>альтернативный workflow] -. opt-in .-> P
```

## Границы компонентов

- Перед выбором модели `requirements_formalizer.py` выделяет применимые условия и вопросы.
  Клиент дополняет их смысловой проверкой. `requirements_intake.py` хранит незаконченные
  постановки в `.vanguard/jobs/<id>/requirements.json`. У них ещё нет плана для запуска.
- При импорте анализируется подтверждённая новая цель. История не заполняет поля.
  Контроллер переносит условия в начало спецификации до хеширования. Исследование получает их в
  `charter.md`. Команда `steer` проверяет новый текст перед постановкой в очередь локального исполнителя.
  Готовые планы и их продолжение сохраняют прежний контракт.

- `mcp_server.py`: local stdio API между чатом и durable workflow. Проверяет Git-root, размер
  постановки и task ID, сохраняет hash плана, запускает detached worker и отдаёт компактный статус.
  Usage tool читает только run выбранного проекта. MCP не открывает сетевой порт и не принимает
  произвольные shell-команды.
- `client_setup.py`: подключает Codex через CLI и объединяет OpenCode JSON-конфигурацию. Не меняет
  чужие MCP-серверы, устанавливает portable skill отдельно и задаёт подтверждение запуска/resume.
- `.agents/skills/vanguard-orchestrator`: workflow агента для поиска активного проекта, планирования,
  выполнения после разрешения пользователя, checkpoints и долговечных исследований. Диалог, голос,
  диктовка и основные разрешения принадлежат выбранному клиенту.
- `cli.py`: те же операции доступны через `connect codex|opencode`, `start`, research, status/resume,
  usage и review-learning; usage раздельно показывает прямые model API calls и usage events Codex CLI,
  если клиент их вернул; `worker-run` — внутренний entrypoint фонового запуска.
- `voice_input.py`: локальный микрофон и GGUF Whisper остаются в legacy desktop-клиенте как
  необязательный fallback. В Codex предпочтителен native input клиента; аудио Vanguard в Codex не отправляет.

- `contracts.py`: проверяет структуру плана, bounded goal, пути, зависимости и команды до исполнения.
- `goal`: каждый запрос получает objective, наблюдаемые критерии успеха, статус и следующее
  действие. Совместимость со старыми планами сохраняется через детерминированный fallback, но новые
  планировщики должны возвращать цель явно.
- `runner.py`: готовность DAG, ограничения одновременной записи, OS-lock одного запуска,
  worktree, machine-readable Git snapshots, коммиты, merge, gates, атомарные снимки состояния и
  продолжение. Агентская Git-процедура — в [GIT-FOR-AGENTS.md](GIT-FOR-AGENTS.md).
- `evaluation.py`: controller-owned versioned manifests for each task/attempt and run-level
  checks. It records phase transitions, redacted argv shape, durations, exit codes and Git
  revisions without copying prompts, transcripts or worker payloads. `evaluation_replay.py`
  exposes only metadata summaries and built-in read-only Git diagnostics; replay is explicitly
  diagnostic and never an acceptance verdict.
- `control_plane.py`: versioned run envelope, optional task-scoped dispatch envelope и fail-closed
  metadata contracts для policy decision и operation evidence. Новый run сохраняет
  `run-envelope.json`/`control-plane.jsonl`; при `VANGUARD_CONTROL_PLANE=1` охваченные локальные
  model/tool seams дополнительно пишут `envelope.json`/`dispatch.jsonl`. Это application policy
  boundary, а не OS sandbox; Codex/Hermes subprocess internals остаются opaque. Raw
  prompt/response/secret поля схемами запрещены.
- `coordination.py`: project-scoped OS-locked registry literal path leases. Непересекающиеся
  планы могут работать параллельно; пересекающиеся ждут bounded lease с heartbeat и crash expiry.
  Release проверяет run/owner, а MCP/CLI показывают ожидание и владельца. Это coordination guard,
  не OS sandbox и не автоматическое разрешение Git-конфликтов.
- `agents.py`: адаптеры Hermes/Codex и ограниченный OpenAI-compatible tool loop. Hermes planner
  запускается tool-less в `safe-mode`, Hermes worker получает только `file,terminal`; provider и
  credentials изолированы от плана. Выбранные skills подмешиваются только текущей задаче.
  API-агент не имеет свободного shell-инструмента.
- `skill_security.py`: read-only zero-dependency audit bundle до prompt/tool setup. Сканер не исполняет
  skill, не следует symlink и не отправляет его текст наружу; критические high-confidence findings
  блокируют preload, а отчёт остаётся review-сигналом, не OS sandbox и не доказательством безопасности.
- `integrations/fast-browser`: только выбранная задача Codex получает отдельный stdio MCP через
  вызовные `-c` настройки CLI; auto-approval задаётся только конкретному `browser_batch` tool.
  `browser_batch` объединяет до 16 role/label/placeholder-действий,
  возвращает короткий accessibility snapshot и открывает отдельный headed Edge. Прокси ограничивает
  навигацию точным loopback scheme/host/port; глобальный Codex config и остальные вызовы не меняются.
  Нативные окна и canvas остаются на визуальном CUA.
- `.agents/skills/modern-web-guidance` и `web_guidance.py`: Chrome web guidance подключается к задачам,
  меняющим HTML/CSS/DOM/client JavaScript. Локальному worker доступны только поиск и получение до пяти
  guide IDs; package и corpus закреплены, telemetry выключена. Файловый вывод CLI читается только из
  ограниченного временного пути. Среда npm очищена от user API-токенов и использует пустые config-файлы.
  Backend-задачи не получают этот skill/tool.
- `cli_anything.py` и `.agents/skills/cli-anything`: маршрутизирует только прикладные задачи к
  CLI-Hub или upstream методологии создания agent-native CLI. Hub и выбранные пакеты изолируются
  виртуальной средой активного Git worktree; установка/запуск требуют конкретного одобренного
  действия, а Hub analytics отключён. Локальный worker получает ограниченный catalog lookup;
  запуск app CLI выполняет shell-capable Codex/Hermes.
- `process.py`: argv без оболочки, таймауты с остановкой дерева процессов, ограниченный вывод.
- `memory.py`: реестр фактов SQLite, проектный кэш, очередь доставки и фасад поиска.
- `honcho_memory.py`: проектный адрес назначения, непрозрачные идентификаторы и транспорт Honcho.
- `learning.py`: отчёты по завершённым запускам и повторным категориям ошибок; создаёт только
  review-предложения, а одобренные уроки подаёт похожей задаче как неприоритетную подсказку.
- `launcher.py`: durable task intake, hash плана, lifecycle manifest и запуск проверенной постановки.
- `desktop.py` и `conversations.py`: сохранённый совместимый UI; доступен отдельно, но не обязателен
  и не владеет состоянием.
- `conversations.py`: проектная выборка job-артефактов для списка чатов и отображения истории из request,
  plan, lifecycle, ограниченной части progress log и worker checkpoint. Исходные материалы остаются
  на диске; полная переписка не переигрывается модели.
- `.agents/skills/`: только task-scoped выбор продуктовых и интерфейсных инструкций. Модельный
  планировщик назначает discovery, UX, visual design или accessibility skill по виду работы.
- `research.py`: проектная папка исследования, чекпойнты между CLI-запусками, реестр источников,
  валидация связей claim→source и создание ручного предложения в отдельную общую Knowledge Base.
- `agents.py`: задача с ролью `researcher` автоматически получает `vanguard-research`; планировщик
  помечает исследование этой ролью, а worker получает протокол продолжения без ручных команд от пользователя.

Планировщик предлагает задачи; контроллер не является LLM. Он считает зависимости и выполняет
проверяемую механику обычным кодом. Модель не нужна для ожидания, Git, статуса или сохранения памяти.
После запуска автоматическая сводка также строится обычным кодом; для повторных сигналов нужно
подтверждение человека, а изменение skills или кода самообучением не выполняется.

В Codex-чате запрос проходит через локальный MCP/skill в этот же контроллер. Закрытие окна чата
не является checkpoint: продолжение возможно по сохранённому task ID, если процесс был запущен и
state/evidence записаны. Hermes не является фоновым сервисом сам по себе; он запускается
контроллером на bounded task, а длительность обеспечивается state, попытками, checkpoints и
resume.

## Жизненный цикл

`pending → running → merged`, либо `paused`/`failed`; зависимые от неудачного результата получают `blocked`.
Промежуточная проверка исполнителя не равна приёмке. После его завершения контроллер снова
запускает заданные команды, проверяет разрешённые пути, включая коммиты, сделанные самим агентом,
и объединяет результат. На собранной ветке повторяются проверки всех уже объединённых задач.
Только затем открываются зависимые задачи. После всех задач запускается общий integration gate.

Одинаковые/вложенные writable paths не запускаются одновременно. Независимые worker могут
начать с одного HEAD; повторная проверка после merge ловит регрессии на новой общей версии.
При конфликте merge отменяется в выделенном integration worktree, задача остаётся неуспешной.
Автоматического разрешения конфликтов ценой чужих правок нет.

## Состояние и восстановление

`plan.json`, `SPEC.md`, `state.json`, `events.jsonl`, `run-envelope.json`,
`control-plane.jsonl`, `coordination.json` и `evidence/` лежат в каталоге запуска. Project lease
registry лежит отдельно под `.vanguard/coordination/`. `run-envelope.json` проверяется
при `resume`; журнал control plane не переписывается и отклоняет повреждённые/противоречивые
records.
`state.json` записывается через replace временного файла. OS-lock снимается операционной системой
при падении процесса. Resume требует того же проекта и hash плана, чистой integration-копии и
ожидаемого HEAD. Уже объединённые задачи не запускаются снова. Неудачные попытки сохраняются;
`--retry-failed` создаёт новые worktree и ветки.

Для forensic-разбора дополнительно сохраняется `evaluation/<task>/<attempt>.json` и
`evaluation/run.json`. Эти записи намеренно имеют `provenance: "unverified"`: общий диск между
worker и контроллером не является защитной границей. Контроллер всё равно повторяет acceptance,
integration и final checks собственным вызовом; `vanguard evidence-replay` не может изменить
worktree и не может авторизовать принятие результата.

Если процесс упал между Git-merge-коммитом и записью state, либо кто-то вручную изменил
integration HEAD/файлы, resume останавливается для разбора. Полностью транзакционной связи между
Git и SQLite/JSON нет. Сохранение артефактов предпочтено слепому повтору потенциально выполненного действия.

## Долгая локальная задача и новый контекст

Встроенный worker сохраняет контрольную точку по паре «задача — попытка» внутри текущего worker
worktree. В ней хранятся спецификация, явные заметки агента, хеши наблюдавшихся файлов, очередь
инструментов, журнал «намерение → результат», usage, сообщения текущего окна и архивы окон.
Контекстное окно модели поэтому может обновиться, а работа продолжиться на тех же файлах и
ветке. Сообщения остаются переносимой частью диалога, а не скрытым chain-of-thought.

Интегратор возобновляет сохранённую попытку на той же ветке; он не повторяет уже принятый RED.
Прерванная запись сверяется по хешу до повтора. Если хеш расходится с известным состоянием,
автоматического перезаписывания нет. Прерванная команда проверки получает статус неизвестного
результата и требует осмотра. При повторном безрезультатном цикле контекстов задача ставится на
паузу. После прохождения всех заданных checks на одной и той же версии файлов worker передаёт
управление внешнему gate; контроллер самостоятельно повторяет checks до commit/merge.

Для LM Studio размер реально загруженного экземпляра запрашивается из локального API.
Теоретический максимум карточки модели за фактический контекст не принимается. Размер сериализованных
сообщений оценивается в UTF-8 байтах (не токенизатором) с запасом под генерацию и tool outputs;
если оценка не оставляет безопасный бюджет, работа останавливается. Ограниченное окно не
ограничивает общий проект, но каждая текущая задача и handoff должны помещаться в одно окно.

Пауза из-за бюджета или отсутствия прогресса возобновляется командой `resume` в той же попытке.
Явный `--retry-failed` нужен для исправления неудачной попытки в новом worktree. Лимит
`--max-sessions` действует на один запуск; накопленные окна и история не стираются при продолжении.

## Память

Артефакты запуска и evidence остаются источником истины. SQLite хранит проверенные факты с
локальными указателями на evidence, кэш ссылок и устойчивую очередь доставки. Поиск ограничен
абсолютным путём проекта. Runner передаёт исполнителю до трёх проверенных фактов.

При `memory.backend = "honcho"` и полной конфигурации CLI и runner передают текст поискового
запроса в отдельный workspace проекта. SQLite сопоставляет ранжированные идентификаторы факта
и версии evidence с текущим локальным реестром. При сбое используются сохранённые ссылки или
локальный поиск со статусом `degraded`. При `backend = "sqlite"` работает прежний локальный поиск.

Новые факты с явно одобренным фрагментом и записью очереди сохраняются одной транзакцией.
`memory migrate` ставит в очередь выбранные фрагменты существующих фактов. Запись в Honcho
инициирует оператор командой `memory flush` или `memory retry`. Неопределённый исход фиксируется
перед отправкой. `retry` сверяет его с подтверждёнными сообщениями и повторяет доставку для
записей со статусом `retryable`, чей запрос на запись не начинался.
См. [локальный пример и процедуру восстановления](../examples/honcho-memory.md).

## Долгосрочное исследование

Папка `research/<id>/` в исходном проекте содержит charter/protocol, состояние и append-only
события, реестр источников, реестр утверждений со связями evidence, заметки и синтез. MCP или CLI
создают и проверяют её; внешний клиент ищет источники и обновляет материалы. Команда
`research checkpoint` сохраняет передачу, а `research validate` проверяет структуру и связи.
Соседняя общая база содержит только предложения до ручного review; автоматического продвижения
в `topics/` нет. Навык `vanguard-research` автоматически применяет CLI checkpoint во внешнем агенте
и `save_progress` в ограниченном Harness worker; пользователь не должен вызывать эти команды сам.
Встроенный LocalWorker поддерживает опциональный поиск Google и DuckDuckGo через Obscura CDP только
при включённом оператором `[web_search].enabled` и явном согласии researcher-задачи. Результаты
недоверенные; произвольного `web_fetch` нет. Реальный CDP endpoint и его изоляция/egress требуют
отдельной эксплуатационной проверки ([спецификация](specs/localworker-obscura-search.md)). Полный вывод
и остальные границы приведены в [LONG-RUNNING-RESEARCH.md](LONG-RUNNING-RESEARCH.md).

## Реальные ограничения

Worktree — изоляция рабочих копий, а не доступа к ОС. Приёмочные команды считаются доверенным
кодом пользователя; их argv требуется просмотреть после генерации моделью. Hermes/Codex имеют
свои системы инструментов и разрешений. Проверка diff ловит случайный выход за scope, но не
защищает от намеренно вредоносного процесса, игнорируемых файлов или изменения внешних ресурсов.
Фильтр приватных путей не является DLP-системой: пользователь сам отвечает за допустимость контекста
при выборе удалённого API. Логи могут содержать исходный код и результаты инструментов.

Важно: по умолчанию внешние acceptance-команды контроллер запускает через `process.run` от имени пользователя;
это не означает, что они наследуют sandbox Codex worker. После подтверждённого MCP-запуска worker
использует sandbox и policy своего профиля Codex. Для недоверенного кода нужна дополнительная
изоляция процессов, очищенное окружение и более узкие лимиты до запуска проекта. Подробный анализ
и план усиления находятся в [LONG-RUNNING-RESEARCH.md](LONG-RUNNING-RESEARCH.md).
Опциональный режим контейнерных проверок описан в
[harness-reliability.md](specs/harness-reliability.md).

Control-plane P0 фиксирует metadata, а P1 перехватывает охваченные локальные model/tool calls до
dispatch и оставляет redacted evidence. Это всё ещё не short-lived identity, egress boundary или
OS sandbox; для внешних subprocess нужен отдельный P2 gateway.

Независимое содержательное ревью не заменяется зелёными тестами. Навык `code-review` доступен;
перед переносом integration в основную ветку проверьте спецификацию и diff отдельным проходом.
Runtime не выдаёт качество текста или семантическую корректность за факт из exit code.

Практические выводы из сравнения других harness приведены в
[Agent harnesses guide](AGENT-HARNESSES-GUIDE.md).
