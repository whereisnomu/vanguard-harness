# Установка и проверка

## Обычная установка

Из папки Vanguard выполните `.\tools\bootstrap.ps1`, затем подключите уже установленный
клиент через `Connect Vanguard to Client.cmd`. Обычная установка не устанавливает Hermes,
Ouroboros или standalone Codex. Для проверки команд без сетевых обращений добавьте `-WhatIf`.

Отдельные опции `-WithHermes`, `-WithOuroboros` и `-WithCodex` устанавливают соответствующий
компонент. Ouroboros остаётся экспериментальным альтернативным workflow. Опции `-Dev`,
`-WithVoice` и `-WithHoncho` добавляют зависимости разработки, голоса и памяти. Старый
`-WithAgents` сохраняет установку полного набора, включая плагин Hermes Honcho.

Далее приведена история проверок и инструкции для дополнительных интеграций.

Исторический срез **0.9.3**, 28.11.2026. Среда: Windows x64.
Каталог: `C:/Users/admin/Desktop/projects/vanguard-harness`.

## Установлено локально

| Компонент | Версия / источник | Расположение |
| --- | --- | --- |
| Vanguard | 0.9.3, editable | `.venv/`, `src/vanguard/` |
| Команда `vanguard` | 0.9.3, uv tool editable install | `%USERPROFILE%/.local/bin/vanguard.exe` |
| Локальный голосовой ввод | `sounddevice` 0.5.6 + `transcribe-cpp` 0.5.1 (native provider 0.5.1), локальный Whisper GGUF | `.venv/`; модель остаётся в `%USERPROFILE%/.lmstudio/models/` |
| Python для Vanguard | 3.12.10 | `.venv/Scripts/python.exe` |
| Hermes Agent | tag v0.23.4, commit 8fc0374447313e276f6b9a2764bfc750190c966a | `.tools/sources/hermes-release`, `.tools/hermes-env/` |
| Python для Hermes | 3.14.10, установлен через uv | `.tools/hermes-env/Scripts/python.exe` |
| Ouroboros | ouroboros-ai 0.65.7, MCP extra | `.tools/ouroboros-env/` |
| MCP SDK для Ouroboros | 2.3.0 | его отдельное окружение |
| Honcho Python SDK | honcho-ai 2.9.0 | `.venv/` |
| Honcho Hermes Plugin | catalog 1.2.0, pin 894b88321872e01702a1aa638ddfdde6ad60f173 | профиль `.tools/hermes-home/`, отключён до настройки сервера |
| Codex CLI | @openai/codex 0.172.0, side-by-side | `.tools/codex/` |
| Навыки Matt Pocock | 25, commit 6f7f7831a625f040a8e06a0e7954826b87ce775a | `.agents/skills/` |
| Modern Web Guidance | GoogleChrome, CLI 1.0.2, upstream commit 2b4aa13a72dd47cd135b06ce5abfccd92e19b24f, Apache-2.0 | `.agents/skills/modern-web-guidance/`; npm cache `.tools/npm-cache/` |
| Node.js / npm | v26.5.0 / 11.17.0; Node.js 22+ required by the web guidance CLI | system install; package is fetched on first web lookup |
| Собственный skill | vanguard-build | `.agents/skills/vanguard-build/` |
| Собственный skill | vanguard-research | `.agents/skills/vanguard-research/`, `C:/Users/admin/.codex/skills/vanguard-research/` |
| pytest / ruff | 9.2.0 / 0.17.6 | `.venv/` |
| Python MCP SDK | 1.30.0, extra `clients` | `.venv/`, stdio server `vanguard.mcp_server` |
| CLI-Hub | `cli-anything-hub` 0.4.1, exact versions and hashes in the integration lock | Per Git project: `.vanguard/tools/cli-anything/`; analytics disabled |
| CLI-Anything skill | Upstream commit `34f519533bc175d2fe287ab8316b0dd99bb9cc43`, Apache-2.0 resources | `.agents/skills/cli-anything/` |
| OpenCode | не установлен | setup command writes compatible global config; not live-tested here |

У Hermes пакетная версия при source-install может показываться как `0.0.0`; проверенная
версия определяется официальным Git-тегом/commit и `hermes --version`, а не этой заглушкой metadata.
Его зависимости установлены через официальный `uv.lock`, с предусмотренными upstream overrides.
Окружения разделены; зависимости Ouroboros MCP 2 и Hermes не смешивались с основным Python.

25 навыков Pocock также добавлены в пользовательский `C:/Users/admin/.codex/skills/`.
Существующие `grill-me`/`grilling` сохранены, собственный `vanguard-build` добавлен отдельно.
Новые пользовательские навыки доступны со следующего сообщения. Для нового checkout достаточно
проектного каталога `.agents/skills/`; глобальная установка не обязательна.

## Headless-подключение к Codex

Основной интерфейс 0.9.3 — чат выбранного клиента. `Connect Vanguard to Codex.cmd` выполняет
`vanguard connect codex`: Codex CLI добавляет локальный stdio MCP к существующему user config,
в `~/.agents/skills/vanguard-orchestrator` устанавливается portable skill, а запуск/продолжение
получают `approval_mode="prompt"`. Настройка не заменяет ранее зарегистрированные MCP-серверы.
После неё Codex Desktop нужно перезапустить. Детали подключения приведены в
[CLIENT-CONNECTIONS.md](CLIENT-CONNECTIONS.md).

Дочерний Codex CLI настроен через ChatGPT авторизацию на этой машине. Живая многошаговая задача
через прямой CLI Harness прошла в версии 0.9.1; полный вызов запуска/продолжения через чат Codex и MCP
остаётся отдельной проверкой. Usage доступны через read-only MCP tool `vanguard_usage_report` в чате
и CLI `vanguard usage <run_dir>`; counters Codex CLI не являются измерителем квоты Plus. Фактические
ограничения проверяются в аккаунте ChatGPT/Codex.

## Фактические проверки

- Версия 0.9.2 добавляет команду `vanguard anything`: pinned CLI-Hub bootstrap, поиск/информация о
  готовых инструментах и управление ими в project-local virtualenv; `--approve` обязателен для
  установки, обновления, удаления, запуска приложения и неизвестных команд. `CLI_HUB_NO_ANALYTICS=1`
  выставляется автоматически. Codex skill подключается к задачам каталога и разработки CLI harness.
  Реальный CLI-Hub установлен и вызван на локальном Git-проекте; подробный результат smoke-вызова
  добавлен в `verification.json`. Системный Python и системные приложения интеграция не меняет.

- Версия 0.9.1 исправляет usage report: он читает JSONL-события `turn.completed` Codex CLI
  из сохранённых worker evidence и суммирует input/cached input/output/reasoning tokens отдельно
  от прямых API calls. Проверен живой run `999d4087724d`: пять Codex worker runs и пять model turns,
  1 262 654 input tokens (из них 1 133 184 cached), 8 781 output tokens, 1 271 435 всего по данным CLI.
  Эти counters не показывают фактический лимит или стоимость Plus. Примерное исследование/разработка
  разделились на пять задач и полностью прошло integration checks; семь тестов и CLI-демо прошли,
  независимый reviewer не нашёл blockers. Артефакт сохранён в `examples/high-extension-loop-demo/`.
  Отдельно: **152 pytest passed, 3 skipped**, Ruff без замечаний, fixture demo прошёл без AI.
  После этого замера planner prompt уточнён в пользу минимального числа действительно независимых задач.
  Это правило ещё требует следующей живой A/B-проверки; текущий пример показывает только baseline расхода
  для пяти последовательных worker запусков. Первый RED worker теста ядра был `AttributeError` отсутствующей
  функции, не поведенческим assertion; поэтому TDD-указание Codex worker дополнено требованием валидного
  assertion-level RED. Это исправление пока не проверялось новым live model run.

- Версия 0.8.0 добавляет запись голоса в desktop composer и локальное распознавание Whisper large-v3-turbo.
  Модель автоматически находится в кэше LM Studio либо выбирается через окно файла. Аудио хранится в памяти
  процесса, не записывается в проект и не отправляется провайдеру; в поле добавляется только проверяемый текст.
  На этой машине найден файл `whisper-large-v3-turbo-F16.gguf` размером 1,625,935,520 байт. Установлен
  Python binding `transcribe-cpp==0.5.1` с Windows CPU/Vulkan provider `0.5.1` и `sounddevice==0.5.6`.
  Модель проверена на синтетической русской фразе: транскрипт получен через Vulkan1 на NVIDIA RTX 5070.
  Полный прогон: **135 passed, 3 skipped**; `ruff check src tests tools` прошёл без замечаний.
  Buzz также установлен и содержит отдельные веса `large-v3-turbo.pt` (~1.62 GB), но этот формат не
  подходит текущему in-memory GGUF адаптеру; Vanguard использует уже имеющуюся GGUF-модель, а Buzz
  остаётся самостоятельным приложением для распознавания аудиофайлов. Ничего не скачивали повторно.

- Версия 0.7.0 подключает upstream Modern Web Guidance 1.0.2 и corpus `2026_11_16-268fb9ea`. Planner
  назначает skill HTML/CSS/DOM/client-JS задачам; local worker получает только `search`/`retrieve`.
  Наблюдаемый live CLI search вернул guide IDs, retrieve загрузил полный `dialog` guide (12 919 bytes,
  233 lines). Child npm process работал с telemetry off, пустыми user/global npmrc и без наследования
  API-токенов. Версионный ZIP шаблона: `../vanguard-harness-template-0.7.0-modern-web-guidance.zip`;
  CRC и список вложенных runtime-файлов записаны в `verification.json`. Финальные проверки: **100 pytest**,
  Ruff, fixture demo (`NO AI`), research validate (37 источников / 19 claims), CLI help и рендер/визуальная
  проверка диаграммы 2200×1700. Живую задачу модели через LM Studio/Codex не запускал; нужен pilot на
  пользовательских web-задачах для оценки качества и контекстной экономии.

- Версия 0.6.0 добавляет desktop UI, жизненный цикл задачи в `lifecycle.json`, подтверждение сохранённого
  плана с привязкой к SHA-256 и Git HEAD и кнопку продолжения исследования из `state.json`. Чистая установка
  выполнена offline с extra-группами `dev` и `honcho`; проверены entrypoints CLI/UI. Полный прогон:
  **88 pytest-тестов**, Ruff, fixture demo двух зависимых задач (NO AI), проверка research workspace —
  34 источника / 16 claims, отрендерена архитектурная PNG. Живой Codex/LM Studio run этой версии не проводился;
  worktrees не являются OS sandbox, а GUI ещё нужен пользовательский пилот.

- Версия 0.5.0 добавляет автоматическую project-scoped сводку контекстов и исходов задач, стабильные
  предложения при повторе категории сбоя в разных runs, меню/CLI review и внесение одобренного урока
  в SQLite-память с evidence. Отчёт строится без дополнительного LLM-вызова; skills и код автоматически
  не меняются. Проверены project isolation, отказ от автопродвижения после единичного сбоя, approve/reject,
  проверка целостности proposal/evidence, передача только совпадающей задаче и автоматическое обновление
  после run. Полный прогон: **80 pytest-тестов**, Ruff и детерминированный fixture demo без вызова модели;
  новая архитектурная PNG визуально проверена на 2200×1700. Создан отдельный шаблонный архив на 155
  файлов, CRC проверен; `.venv`, `.tools` и runtime-state не включались. Подробности в `verification.json`.

- Версия 0.3.0 добавила исследовательский workspace в проектном Git, durable CLI checkpoint,
  проверку связей claim→source и отдельную review-gated общую Knowledge Base. Проверены
  `research init/status/checkpoint/validate`, создание KB, предложение без публикации и оба пункта меню.
  Тогдашний прогон содержал 67 тестов; отчёт сохранён в `verification.json`.

- Версия 0.4.0 автоматически подключает `vanguard-research` к worker-задачам роли `researcher`;
  skill также установлен в пользовательский Codex, а общий `research` skill направляет durable
  Vanguard studies к нему. Runtime-конфиг больше не содержит Meta API profile: исполнители — Codex
  с ChatGPT или локальная LM Studio; Muse/Spark остаётся исследовательским источником идей.
  Проверка 0.4.0: **71 pytest-тест**, Ruff, skill validation, маршрут Meta, рендер диаграммы и
  CRC-шаблон; итог заносится в `verification.json`.

- В версии 0.2.1 меню по умолчанию отправляет создание плана и задачи в Codex CLI, авторизованный
  через ChatGPT; локальная LM Studio выбирается вторым вариантом. `codex login status` на этой
  машине сообщает `Logged in using ChatGPT`. Для режима Plus Harness отклоняет CLI, вошедший через
  API key. Маршрут планирования использует read-only sandbox; реализация идёт в отдельном worktree.
- Обвязка Codex проверена модульными тестами и fake CLI. Полный живой запуск Codex worker из
  текущей среды не подтверждён: вложенный CLI ранее блокировал исполнение команд политикой/runtime.
  Мы не обходили этот запрет; поэтому не заявляем здесь живую проверку Codex-исполнителя.
- Повторная проверка после подключения меню Codex: **58 pytest-тестов**, Ruff, синхронизация
  `.venv` на 0.2.1; `Start Vanguard.cmd` с выбором `0` корректно завершился; `codex login status`
  подтвердил `Logged in using ChatGPT`.

- Финальная проверка версии 0.2.0: **53 pytest-теста**, Ruff, проверка примера контракта,
  SHA pin upstream и запуск/выход из Windows CLI-меню прошли с кодом 0. Команда для повтора:
  `.venv/Scripts/python.exe -m pytest -q`. Полный протокол находится в `verification.json`.
- Проверки CLI, графа, scope, Git-интеграции, независимого параллелизма, сериализации общих
  файлов, ошибок, resume, памяти и HTTP tool loop находятся в `tests/`.
- Успешный fixture-demo собрал два зависимых результата и прошёл четыре итоговых поведенческих
  теста. В этом режиме модель не вызывается.
- На реальном установленном `qwen3.8-9b-abliterated-25` проверены chat и структурированный
  tool call с возвратом значения через ваш сохранённый `legacy/tools/probe-lmstudio.mjs`.
- Реальный API-worker прошёл полный двухзадачный demo с RED/GREEN, merge и четырьмя итоговыми
  unittest-проверками. Run: `.vanguard/runs/demo-460ad72128`; состояние `complete`.
  На успешной завершающей попытке workers заняли около 37 и 18 секунд. Это один маленький пример,
  а не benchmark больших проектов. С учётом сохранённых неудачных попыток API сообщил
  24 вызова и 35 598 токенов; эти числа не означают деньги или лимит подписки.
- Проверка показала два практических нюанса 9B: иногда отсутствует финальный текст после
  успешного инструментального действия; иногда генерируются пробелы на пустых строках.
  Первый случай допускает передачу во внешние gates после наблюдённой успешной проверки,
  второй возвращает модели диагностическую обратную связь. Контроль scope и тестов сохранён.
- `ooo --version`, CLI и MCP initialize/list_tools проверены: сервер `ouroboros-mcp`, 37 инструментов.
  При этом модель не вызывалась; работа всех 37 операций не считается проверенной.
- Hermes `--version` и CLI-флаги проверены. Живой двухзадачный demo через Hermes + ту же 9B
  также прошёл RED/GREEN, сборку и четыре итоговых теста: `.vanguard/runs/demo-7ff0a30c13`,
  состояние `complete`. Первая попытка второй задачи добавила лишний тестовый wrapper и была
  отклонена по scope; после уточнения точного worktree, интерпретатора и команды проверки
  повтор принят без расширения разрешённых путей. Эта попытка также сохранена.
- Версия 0.2.0 проверена на локальной `qwen/qwen3.5-9b` через LM Studio с загруженным
  контекстом 32 768: отдельная задача продолжалась после остановки CLI в том же attempt/worktree,
  прошла восемь контекстных окон, acceptance check, независимый integration gate и была слита.
  Run: `.vanguard/live-resume-smoke/83a59c78/run`; сначала запуск остановили лимитом одного окна,
  затем отдельный `vanguard resume` завершил ту же задачу. Скачивания модели не было.
- Дополнительный stress-test с искусственным лимитом двух model calls на окно в более сложном
  двухзадачном demo остановился безопасной паузой: маленькая модель повторяла попытку изменить
  файл соседней задачи. Scope не был расширен, результат не сливался. Это не засчитано как
  завершённый прогон; опыт использован, чтобы передавать точный scope и последние причины отказа.
- SDK Honcho проверен локальными тестами адаптера: разные проекты получают разные workspace,
  наружу передаётся только выбранный текст. Реальный сервер/аккаунт не подключён.
- Дочерний Codex CLI в текущем окружении не смог исполнить команды из-за политики/сервиса
  runtime. Проверка Harness поймала это, несмотря на exit code 0 самого CLI. Профиль оставлен
  опциональным; работоспособность shell в таком дочернем запуске не заявляется.

Точный результат последнего прогона тестов, версии, сохранность legacy и живые запуски —
в [verification.json](../verification.json). Не подменяйте fixture или mock успешной проверкой LLM.

## Запуск модели

LM Studio был установлен до задачи; новые веса не скачивались. Для явного тестового запуска:

Для режима LM Studio используйте интерактивный сценарий из [START-HERE-RU.md](../START-HERE-RU.md)
или запустите `Start Vanguard.cmd` и выберите локального исполнителя `2`. Меню подберёт модель и
при необходимости загрузит её из локального кэша LM Studio. Оно не скачивает веса.

```powershell
lms load qwen3.8-9b-abliterated-25 --identifier vanguard-local --context-length 16384 --ttl 300 --yes
lms server start --bind 127.0.0.1 --port 1234
.venv/Scripts/vanguard.exe models
.venv/Scripts/python.exe tools/demo.py --profile lmstudio --model vanguard-local
```

Контекст 16 384 здесь — настройка тестового экземпляра, не требование менять обычный профиль
LM Studio. По списку `/models` могут возвращаться и доступные, но ещё не загруженные модели;
поэтому передавайте точный `--model`, а не полагайтесь на автоматический выбор из нескольких ID.
Работа API не доказывает, что любая доступная модель годится для tool calling.

После проверок тестовый Hermes gateway остановлен, тестовая модель выгружена, сервер LM Studio
возвращён в исходное состояние OFF. Автозапуск сервисов не настраивался. Перед живой работой
выполните команды загрузки/запуска выше; `doctor` без запущенного сервера покажет это явно.

Hermes использует отдельный `HERMES_HOME`. Основной профиль Vanguard теперь явно направляет его
через `openai-codex`, но авторизация Hermes отдельная и намеренно не выполняется автоматически:

```powershell
./tools/hermes.ps1 auth add openai-codex
./tools/hermes.ps1 config set model.provider openai-codex
./tools/hermes.ps1 config set model.default gpt-6.2-sol
./tools/hermes.ps1 config unset model.base_url
./tools/hermes.ps1 config set model.context_length 500000
./tools/hermes.ps1 chat --provider openai-codex --model gpt-6.2-sol --toolsets file,terminal
```

Для Codex-маршрута `model.base_url` должен быть unset: иначе старый адрес LM Studio
может переопределить provider. Hermes требует минимум 64K контекста; в каталоге Hermes
для `gpt-6.2-sol` указано 500K. `vanguard doctor` проверяет эти условия до запуска
долгого planner/worker. Planner Vanguard не использует `--safe-mode`, поскольку этот
режим игнорирует рабочий `HERMES_HOME/config.yaml` и может зависнуть вместо понятной
ошибки preflight.

Если нужен полностью локальный smoke-test, можно явно выбрать LM Studio:

```powershell
./tools/hermes.ps1 --version
./tools/hermes.ps1 chat --provider lmstudio --model vanguard-local --toolsets file,terminal
.venv/Scripts/python.exe tools/demo.py --profile hermes --model vanguard-local
```

Измените `harness.toml` только для явного выбора другого provider/model. Секреты не копируются из
других клиентов и не записываются в планы/evidence. Профиль ограничен 24 turns; worker включает
только `file,terminal`. `hermes --version` доказывает только установку CLI, а не готовность
провайдера или доступность модели.

## Honcho и Meta: что требует вашего доступа

Ключ Honcho не найден и не создавался. Сервер Honcho с PostgreSQL/другой инфраструктурой
не разворачивался. Локальная память Vanguard работает без него. Для серверной памяти:

1. В `[memory]` задайте адрес своего сервера либо используйте настроенный Honcho API.
2. Передайте `HONCHO_API_KEY` через окружение, если он требуется; не вставляйте ключ в чат или Git.
3. Выполните `memory --repo ... --export chosen-memory.json`, затем явно выбранный
   `honcho-sync chosen-memory.json --session PROJECT_SESSION`.

Workspace получает суффикс от идентификатора проекта, чтобы проекты не делили серверную память.
Для памяти самого Hermes активируйте установленный plugin и пройдите `hermes memory setup`.
Включённый plugin может отправлять разговоры по своей конфигурации; это отдельный режим
от ограниченного экспорта Vanguard. Сейчас plugin оставлен отключённым.

Meta API не входит в конфигурацию рабочего маршрута и не используется. Muse/Spark остаётся
исследовательским источником архитектурных идей; профиль Meta API удалён из `harness.toml`.
Платные подписки, облачные машины и API-ключи для него не нужны.

## Ouroboros и MCP

```powershell
./tools/ouroboros.ps1 --version
./tools/ouroboros.ps1 mcp serve --runtime codex --llm-backend codex
.tools/ouroboros-env/Scripts/python.exe tools/probe-ouroboros.py
```

Для подключения к MCP-клиенту используйте [mcp.servers.json](../integrations/mcp.servers.json).
Это сгенерированный файл для текущего пути. После переноса каталога выполните
`python tools/configure-integrations.py --ouroboros`. Файл не активирует сервер глобально во всех клиентах.
Наличие MCP handshake не устраняет ограничения shell у выбранного Codex runtime.

## Локальный браузер для Codex

Нужны Node.js 20 или новее, npm, установленный Microsoft Edge и интерактивный рабочий стол.
Из корня установки Vanguard выполните в PowerShell:

```powershell
.venv/Scripts/python.exe tools/fast-browser-setup.py setup
.venv/Scripts/python.exe tools/fast-browser-setup.py doctor
```

`setup` запускает `npm ci` по lockfile в `integrations/fast-browser`. Первая установка может
скачать закреплённый пакет `playwright-core@1.65.1`. npm использует локальный кэш
`.tools/fast-browser-npm-cache/`, отдельные пустые user/global npmrc и отключённые установочные
скрипты. Браузер берётся из установленного Edge.

`doctor` запускает тот же MCP-сервер, что и Codex, и запрашивает accessibility snapshot пустой
вкладки Edge. Запускайте его из интерактивной сессии координатора. Worker-тесты используют
подставной процесс и не запускают браузер.

Планировщик может добавить `vanguard-fast-browser` только выбранной задаче профиля `codex`, которой
нужно проверить работающий веб-интерфейс на `localhost`, `127.0.0.1` или `[::1]`. MCP-конфигурация
передаётся в этот вызов Codex CLI; обычные задачи и пользовательский `config.toml` не меняются.
Браузерный MCP-сервер принимает декларативные действия и ограничивает запросы выбранным loopback-origin.
См. [спецификацию и границы](specs/vanguard-fast-browser.md).

Чтобы сравнить режимы на локальной тестовой форме, после `setup` выполните:

```powershell
.venv/Scripts/python.exe tools/benchmark-fast-browser.py --trials 3
```

Benchmark сравнивает несколько screenshot-per-action вызовов с одним доступным batch-вызовом;
он исключает модельную инференцию и не является прямым сравнением с Codex native computer use.
Последние версии среды, live acceptance и ограничения записаны в
[fast-browser release check](fast-browser-release.md).

## Повторить установку

```powershell
./tools/bootstrap.ps1
./tools/bootstrap.ps1 -Dev
# При необходимости выберите отдельную интеграцию
./tools/bootstrap.ps1 -WithHermes
./tools/bootstrap.ps1 -WithOuroboros
```

Нужны Git, uv, а для опционального standalone Codex — Node/npm. Основной набор фиксируется
в `uv.lock`, Hermes — в upstream `uv.lock` и commit, Ouroboros — отдельным requirements lock,
Codex — npm package-lock. Существующие профиль/ключи не перезаписываются.
Установка из сети требует времени; полные образы Docker и второй framework для SDD не нужны.
