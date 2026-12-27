# Длительная исследовательская работа и безопасное развитие Harness

Дата исследования: **27 ноября 2026 года**. Файловый контур создан в 0.3.0; версия 0.4.0 добавляет
автоматическое подключение навыка к задачам роли `researcher` и исправляет маршрутизацию Meta API.
Документ ниже разделяет автоматизированные действия, отсутствующие возможности и оставшиеся риски.

## Краткий вывод

В Vanguard уже есть важная основа многочасовой работы: граф задач, сохранённый run state,
event log, Git worktrees, `resume`, evidence и контрольные точки встроенного LocalWorker.
Значит, не хватает не «памяти вообще», а отдельного исследовательского контура, который ведёт
вопрос, поиск, источники, извлечённые утверждения, противоречия и утверждённые документы как
версионируемые артефакты. Текущая SQLite-память — краткие факты результата с путём к evidence;
это не база знаний, не каталог источников и не RAG.

Второй пробел — разница между **сохранённым ходом проекта** и **непрерывно работающим фоновым
процессом**. `resume` умеет продолжить сохранённый Vanguard run вручную; Windows CLI не является
службой, которая сама переживает перезагрузку, ждёт квот/человека и запускает работу через сутки.
Контекстная смена полностью контролируется только встроенным LocalWorker. Codex и Hermes управляют
собственным контекстом внутри CLI.

## Что в текущем Vanguard уже работает

- `runner.py` выполняет граф задач, блокирует параллельные пересечения writable paths, создаёт
  worktree и integration-ветку, сохраняет `state.json` и `events.jsonl`, повторно запускает gates,
  умеет продолжать сохранённые task checkpoints и останавливается при неоднозначных состояниях.
- `sessions.py` у LocalWorker сохраняет состояние «задача — попытка»: заметки, наблюдавшиеся файлы,
  очередь инструментов, события, usage, диалог и архивы контекстных окон.
- В корне запуска создаются план, спецификация, evidence и рабочие копии. Граф проверяется до
  исполнения; результат принимается только после внешних проверок контроллера.
- `memory.py` хранит короткие факты с evidence pointer в SQLite и разделяет поиск по проекту.
  Поиск сейчас буквальный по подстроке; жизненного цикла доказательств/утверждений в ней нет.
- План смотрит человек, но плановые проверки — исполняемый код. Codex/Hermes имеют инструменты
  с собственными системами разрешений; Git worktree ограничивает место интеграции, а не всю ОС.

Источники по устойчивому процессу: [`docs/ARCHITECTURE.md`](ARCHITECTURE.md),
[`docs/specs/durable-local-workers.md`](specs/durable-local-workers.md), `runner.py`,
`sessions.py`, `memory.py`.

## Что не покрыто

1. **Исследовательский протокол и поиск.** Нет отдельной сущности «исследование» с вопросом,
   границами, критериями включения/исключения, запросами к базам и журналом, что и когда искали.
2. **Реестр источников.** Нет нормализованной карточки источника: стабильный URL/DOI, издатель,
   дата публикации/версии, дата доступа, сохранённый идентификатор/хеш, уровень доверия и доступность.
3. **Трассировка утверждение → свидетельство.** Evidence запуска — преимущественно технический
   вывод worker/check. Нет отдельного проверяемого claim ledger с цитатой/страницей/контекстом,
   поддерживающими и опровергающими источниками, датой проверки и статусом актуальности.
4. **Редакционный путь в knowledge base.** Нет состояний «черновик → проверка → принято → устарело»,
   сравнения новой версии с прошлой, связывания ADR/решений и правил, а также отдельного человеческого
   утверждения перед продвижением выводов в постоянное знание.
5. **Долгая очередь и обслуживание.** Нет нативного фонового сервиса, расписания, ожидания квоты,
   повторного запуска по таймеру, календаря человеческих согласований или панели нескольких проектов.
   Есть ручной `resume`, файлы и состояния одного запуска.
6. **Сквозная воспроизводимость.** Не все исследовательские артефакты связываются с точной моделью,
   версией Harness/skills, шаблоном запроса, параметрами поиска, созданными source records и версией
   knowledge-документа. Token/usage report сам по себе не даёт причинной истории.
7. **Восстановление из резервной копии.** В run state есть атомарная запись отдельных JSON, но
   нет общей backup/restore-процедуры для проекта, SQLite, исходного Git, вложенных worktree и
   исследовательского каталога с регулярной проверкой восстановления.
8. **Границы для недоверенного материала.** При поиске в интернете страницы, PDF, README, MCP-ответы
   и комментарии становятся потенциальными indirect prompt-injection входами. В инструкции это
   признаётся, но исследовательский workflow не ставит метку доверия источника и не разводит сбор
   доказательств и исполнение команд как отдельные роли.

## Первый реализованный этап: файловый research workspace

При запросе исследования агент сам находит или создаёт workspace через `vanguard research init`.
Навык `vanguard-research` доступен глобально в Codex и автоматически добавляется Harness к задачам
с ролью `researcher`. Агент сам читает состояние, декомпозирует вопрос, ведёт независимые заметки,
реестр источников/утверждений и synthesis, затем валидирует и сохраняет checkpoint. Пользователь
задаёт вопрос; вручную запускать `status`/`checkpoint` не требуется. Workspace остаётся новой папкой
в Git-проекте и не перезаписывает существующие файлы. Она содержит `charter.md`, `protocol.md`, `state.json`, append-only
`events.jsonl`, реестр `sources.jsonl`, реестр `claims.jsonl`, `synthesis.md`, заметки и локальные
черновики. `status` показывает сохранённую передачу; `checkpoint` фиксирует сделанное, следующий
шаг и открытые вопросы между процессами и контекстами; `validate` проверяет формат source/claim
записей и ссылки из утверждений на источники.

Общая база знаний вынесена в отдельный Git-репозиторий, указанный в `[research].knowledge_base`.
`propose-kb` создаёт в ней только файл предложения со ссылками и секцией человеческого решения.
Команда не публикует его в `topics/`; пользователь проверяет diff и источники, после чего вручную
утверждает и переносит вывод в каноническую базу. Проектные материалы остаются в репозитории
исследования. Такое разделение хранит выводы рядом с проектом и не превращает непроверенное
содержимое веб-страниц в инструкции или глобальную память.

Продолжать workspace можно обычным запросом агенту в проекте. CLI-команды также доступны для
диагностики, скриптов и аварийного восстановления:

```powershell
vanguard research init --repo C:/path/to/clean-project --slug agent-safety --question "Как безопасно запускать длительных агентов?"
vanguard research status --workspace C:/path/to/clean-project/research/agent-safety
vanguard research validate --workspace C:/path/to/clean-project/research/agent-safety
vanguard research checkpoint --workspace C:/path/to/clean-project/research/agent-safety --done "Сверены два официальных источника" --next-action "Проверить альтернативные модели изоляции" --phase searching
vanguard research propose-kb --workspace C:/path/to/clean-project/research/agent-safety
```

Схема и допустимые значения описаны в `protocol.md`. Codex в среде с поисковым инструментом может
выполнять внешний поиск и продолжать после нового контекста; local LM Studio worker автоматически
ведёт workspace, но не получает браузер/интернет-инструмент этим изменением. Фоновый демон,
расписание, автоматическое продолжение после перезагрузки и enforcement research-wide budget не
реализованы.

## Рекомендуемый следующий этап исследования

Следующий шаг — не новый сервер, vector DB или ещё один оркестратор, а контролируемое получение
источников, автоматическая проверка цитат и ссылок, измеримые run-wide бюджеты и проверенная
backup/restore-процедура. Уже реализованный файловый слой ведёт следующие артефакты:

```text
research/<research-id>/
  charter.md              # вопрос, цель, границы, критерии завершения и риски
  protocol.md             # план поиска, источники, запросы, inclusion/exclusion
  state.json              # фаза, открытые задачи, блокеры, resume pointer
  events.jsonl            # append-only переходы, действия и результаты
  sources.jsonl           # записи источников, версии, URL/DOI, даты, хеши и trust label
  claims.jsonl            # атомарные утверждения и связи с источниками/evidence
  notes/                  # заметки по источникам/подвопросам
  synthesis.md            # синтез, противоречия, ограничения, открытые вопросы
  proposals/               # локальные черновики knowledge-base
```

Связывать утверждение не с «ответом модели», а с конкретным source ID + фрагментом/страницей и
описанием того, что именно этот источник поддерживает. Утверждения получают статусы `supported`,
`contradicted`, `mixed`, `unverified`, `stale`; у источника отдельно хранится дата актуальности.
Цитаты делать минимально необходимыми, а большие публикации не копировать без разрешения.
W3C PROV полезен как небольшой язык отношений: артефакт (entity) создан действием (activity), за
которое отвечает агент (agent); итоговый отчёт derived from источников и заметок.

Если работа — систематический обзор, можно использовать PRISMA как адаптируемый шаблон прозрачной
отчётности о поиске и выборе публикаций. PRISMA 2020 создан для систематических обзоров медицинских
вмешательств, поэтому его нельзя выдавать за универсальный стандарт любого инженерного исследования.

## Долговечность без ложного «бесконечного агента»

- Каждая единица работы имеет устойчивый ID, входы/хеши, ограниченный результат и checkpoint;
  новый run или контекст читает актуальные файлы, а не пытается восстановить состояние из истории чата.
- В журнале различать намерение, завершённый результат и неизвестный исход. При неопределённом
  результате внешнее действие сначала сверять с фактическим состоянием; не повторять его вслепую.
- Классифицировать сбои: временный (ограниченный retry/backoff), постоянный (pause + указать блокер),
  неоднозначное действие (pause + reconciliation), отрицательный научный результат (это результат,
  а не ошибка запуска).
- Операции с внешними эффектами проектировать идемпотентными, либо назначать idempotency key и
  шаг reconciliation. Число попыток, времени и вызовов/квоты фиксировать отдельно на исследование,
  подзадачу и worker.
- Делать checkpoint по завершении фазы и после человеческого решения; иметь проверяемый export/backup
  и периодическую пробу восстановления в новый каталог. Для live SQLite использовать документированный
  online backup API, а не предполагать, что копия одного `.db` всегда образует консистентную резервную копию.
- Первым этапом оставить ручные `resume`/pause из CLI. Перейти к Temporal/другому durable runtime
  только если нужен постоянно работающий scheduler, ожидание дней, внешние сигналы, много процессов
  или наблюдаемая история с worker на разных машинах. Это инфраструктурное решение, не обязательная
  зависимость текущего desktop harness.

Temporal описывает event history/replay для продвижения после падения; документация также разделяет
временные сбои, постоянные сбои и отрицательные результаты. Его Activities рекомендуется делать
идемпотентными из-за повторов. LangGraph полезен как пример keyed-checkpoint модели (`thread_id`),
но указывает, что повтор узла после interrupt может исполнить логику узла заново: checkpoint сам по
себе не делает внешнюю сторону эффекта exactly-once. Эти проекты — ориентиры, а не рекомендация
переписывать Vanguard на их стек.

## Безопасное исследование и разработка

- **Отделить сбор от исполнения.** Для web/document ingestion использовать read-only инструменты
  без терминала/секретов/изменения Git. Содержимое источника всегда помечать как недоверенные данные,
  а не инструкции. Проверять ссылки, MIME/размер/формат, path traversal и архивы до обработки.
- **Выдавать минимальные способности по роли.** Исследователь читает и пишет только свою research
  папку; интегратор меняет только заявленные пути; reviewer читает diff и evidence. Секреты не помещать
  в prompt, логи, общую память или экспорт. Не считать prompt-инструкцию механизмом безопасности.
- **Подтверждать точное рискованное действие.** Перед публикацией, внешней отправкой, удалением,
  изменением workflow/permissions, массовой загрузкой в Knowledge Base или командой с широким scope
  показать человеку конкретный target и diff. Одобрение должно соответствовать именно этому действию.
- **Укрепить gates кода.** Помимо текущих acceptance/integration checks планировать статический анализ,
  dependency/advisory scan, secret scan и threat model по применимости проекта; фиксировать версии
  инструментов и их результаты. Провал security gate блокирует интеграцию, а не попадает в общий
  синтез как будто это проверенная часть.
- **Версионировать доверенное постоянное знание.** Изменения к AGENTS/skills/policies и утверждённой
  базе знаний должны идти отдельным diff с автором, причиной, свидетельствами, review и возвратом к
  прошлой версии. Устойчивую память, созданную агентом из внешних материалов, не повышать автоматически
  до уровня инструкции.
- **Ограничить логирование.** Достаточно хранить задачу, версия запроса/шаблона, ID источников,
  действия, аргументы без секретов, хеши/пути, код и выжимку результата. Полные prompts/source bodies
  хранить только если это нужно, разрешено и защищено; логи сами могут раскрывать проектный код.
- **Проверять восстановление и атаки.** Включить тесты kill/restart после checkpoint, дублированное
  событие, неизвестный исход операции, конфликт версий, stale источник, prompt injection в странице,
  злонамеренный вывод MCP и попытку выйти за path/tool scope. Документировать residual risks.

NIST SSDF даёт общий жизненный цикл: подготовить практики, защищать ПО, выпускать более защищённый
результат и реагировать на уязвимости. NIST AI RMF Generative AI Profile отдельно выделяет данные
происхождения и разные конфигурации human oversight. OWASP GenAI материалы подчёркивают, что prompt
injection не удаётся надёжно устранить только улучшением prompt; нужны least privilege, проверка
структуры/аргументов и подтверждение человеком для consequential действий. Для текущего harness
ключевой вывод — tool permissions и allowlists должны исполняться обычным кодом на tool seam.

## Предлагаемый порядок внедрения

1. **Knowledge/research artifact model** — charter, protocol, source registry, claim ledger,
   synthesis и evidence links; локальные файлы в репозитории, без векторной БД.
2. **Research state machine** — `draft → searching → extracting → synthesizing → review → accepted`
   плюс `paused`, `failed`, `stale`; resume по ID и событие на каждом принятом шаге.
3. **Research gates** — формат источника, обязательная ссылка у фактических утверждений, тесты
   обнаружения битых/устаревших ссылок и human approval перед продвижением в утверждённую KB.
4. **Backup/restore and provenance** — хеш входов, версии инструментов/модели/skills, idempotency
   на командах; restore drill из backup в чистый каталог.
5. **Security profiles and adversarial tests** — read-only research worker, узкий write scope,
   точные human approvals, fixtures prompt injection и source poisoning.
6. **Только при операционной необходимости** — внешний durable scheduler, алерты, OTel tracing,
   серверное хранилище. GenAI semantic conventions OpenTelemetry пока имеют статус Development;
   если внедрять, спрятать экспериментальные атрибуты за одним адаптером и не записывать секретный
   prompt body по умолчанию.

## Источники: официальные/первичные

1. Temporal, [Durable Execution](https://docs.temporal.io/durable-execution): сохранение Event History,
   восстановление после остановки worker, различие временных и постоянных сбоев/отрицательных результатов.
2. Temporal, [Activities](https://docs.temporal.io/activities): Activity lifecycle и рекомендация
   проектировать действия идемпотентными, потому что retries могут повторять их.
3. LangChain, [LangGraph persistence/checkpointers](https://github.com/langchain-ai/docs/blob/main/src/oss/langgraph/checkpointers.mdx):
   thread ID нужен для state lookup/resume; re-invocation выбирает новый ввод, продолжение или replay.
4. W3C, [PROV-DM](https://www.w3.org/TR/prov-dm/): модель provenance для entities, activities,
   agents, derivation и responsibility.
5. PRISMA, [PRISMA 2020](https://www.prisma-statement.org/prisma-2020) и
   [checklist](https://www.prisma-statement.org/prisma-2020-checklist): прозрачная отчётность поиска,
   выбора и flow diagram для систематических обзоров.
6. NIST, [SP 800-218 SSDF v1.1](https://csrc.nist.gov/pubs/sp/800/218/final): secure software
   development practice groups для подготовки, защиты, безопасного выпуска и реагирования.
7. NIST, [AI RMF Generative AI Profile](https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf):
   риск-менеджмент генеративного ИИ, data provenance и human oversight.
8. OWASP GenAI Security Project, [LLM01:2026 Prompt Injection](https://genai.owasp.org/llm2026/llm012026-prompt-injection/)
   и [ASI02:2026 Tool Misuse](https://genai.owasp.org/agentic-applications-2026/asi02-tool-misuse-and-exploitation/):
   недоверенные внешние материалы, least privilege, проверка аргументов, точное подтверждение
   consequential/destructive действий.
9. NIST, [SSDF supplemental mappings](https://csrc.nist.gov/projects/ssdf): официальный обзор
   SSDF, mappings и материалы проекта.
10. Git, [git-worktree](https://git-scm.com/docs/git-worktree): linked working trees и управление
    их жизненным циклом; worktree не заявлен как sandbox ОС.
11. SQLite, [Online Backup API](https://sqlite.org/backup.html) и
    [Write-Ahead Logging](https://www.sqlite.org/wal.html): резервное копирование активной базы
    и особенности WAL durability.
12. OpenTelemetry, [GenAI tool execution conventions](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/execute-tool.md):
    span/event подход к наблюдаемости инструментов; источник помечает эти GenAI conventions как Development.

Все веб-источники проверены 27.11.2026. Руководства поставщиков описывают поведение их собственных
систем; они не являются независимым бенчмарком Vanguard и не доказывают универсальное превосходство
конкретного framework. Исследование не подразумевает установку Temporal, LangGraph или нового сервера.

## Public web search and browsers

Vanguard Research can search and read public sources through HTTP, Blood Browser or
Microsoft Edge with Playwright. The default `auto` backend prefers Blood when
installed and uses HTTP when Blood is absent.
Blood is optional. Install it for the current project or for the current user.
The installed Windows release is the native CLI. Blood's own server and MCP modes
require WSL or Docker on Windows.

From the project directory, examples in PowerShell are

```powershell
vanguard research web --repo . doctor
vanguard research web --repo . install
vanguard research web --repo . install --scope user
vanguard research web --repo . search --query "retrieval augmented generation"
vanguard research web --repo . search --query "retrieval augmented generation" --provider crossref
vanguard research web --repo . search --query "retrieval augmented generation" --provider wikipedia --backend edge
vanguard research web --repo . read --url "https://example.com" --backend edge
vanguard research web --repo . crawl --url "https://example.com" --backend blood --limit 5 --depth 1
```

In this checkout, `.venv/Scripts/python.exe -m vanguard.cli` can replace `vanguard`.
The MCP tool `vanguard_research_web` exposes search, read and crawl to clients after
the server is restarted. Choose `backend=auto`, `blood`, `edge` or `http` explicitly.
An installed Blood that fails verification or loading reports an error. Select
`http` or `edge` explicitly to continue with another engine. OpenAlex and Crossref
always use their HTTP APIs in `auto` mode.
The default web provider tries Bing's public search page, then DuckDuckGo Lite
if Bing fails or returns no results. Each result identifies its search provider.
The `duckduckgo` provider selects DuckDuckGo Lite directly. Search engines may
show challenges or rate-limit requests.
In that case use the client's search tool, Wikipedia search, or the
OpenAlex/Crossref scholarly providers. Bing, DuckDuckGo and Wikipedia support
all three backends. OpenAlex and Crossref use HTTP and may impose quotas.

The install command checks the pinned Blood 0.1.8 release's SHA-256 and version.
The default location is `.vanguard/tools/blood-browser/`. With `--scope user`,
the tool is available to other projects under Vanguard's user data directory.
A project installation takes precedence. The upstream Windows binary is unsigned
and requires x86-64-v3 (AVX2). No system PATH or global configuration is changed.
Edge mode needs Node.js, installed Edge and `playwright-core`. This checkout can use
the existing Fast Browser dependency. Other projects can install the pinned core with
`npm install --prefix .vanguard/tools/research-browser --no-save --ignore-scripts playwright-core@1.65.1`.
The existing Fast Browser remains restricted to loopback; research uses a separate
fresh, headless Edge context.

Crawls accept up to 30 pages and depth 0–2. Link expansion stays within the seed hosts.
Requests are spaced per host, with up to four HTTP or two browser requests in parallel
across different hosts. Page content is untrusted. Public URL validation
and redirect checks are best effort. Blood Browser and Edge are not a security
sandbox and cannot guarantee isolation from private networks or DNS rebinding.
Use network isolation when browsing untrusted sites. Queries and URLs are sent to
the selected external services. Record source URLs and evidence in the research
workspace and verify claims independently.
