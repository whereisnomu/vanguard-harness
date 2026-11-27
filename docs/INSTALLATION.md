# Установка и проверка

Актуальная версия: **0.2.1**, 27.11.2026. Среда: Windows x64, PowerShell.
Каталог: `C:/Users/admin/Desktop/projects/vanguard-harness`.

## Установлено локально

| Компонент | Версия / источник | Расположение |
| --- | --- | --- |
| Vanguard | 0.2.1, editable | `.venv/`, `src/vanguard/` |
| Python для Vanguard | 3.12.10 | `.venv/Scripts/python.exe` |
| Hermes Agent | tag v0.23.4, commit 8fc0374447313e276f6b9a2764bfc750190c966a | `.tools/sources/hermes-release`, `.tools/hermes-env/` |
| Python для Hermes | 3.14.10, установлен через uv | `.tools/hermes-env/Scripts/python.exe` |
| Ouroboros | ouroboros-ai 0.65.7, MCP extra | `.tools/ouroboros-env/` |
| MCP SDK для Ouroboros | 2.3.0 | его отдельное окружение |
| Honcho Python SDK | honcho-ai 2.9.0 | `.venv/` |
| Honcho Hermes Plugin | catalog 1.2.0, pin 894b88321872e01702a1aa638ddfdde6ad60f173 | профиль `.tools/hermes-home/`, отключён до настройки сервера |
| Codex CLI | @openai/codex 0.172.0, side-by-side | `.tools/codex/` |
| Навыки Matt Pocock | 25, commit 6f7f7831a625f040a8e06a0e7954826b87ce775a | `.agents/skills/` |
| Собственный skill | vanguard-build | `.agents/skills/vanguard-build/` |
| pytest / ruff | 9.2.0 / 0.17.6 | `.venv/` |

У Hermes пакетная версия при source-install может показываться как `0.0.0`; проверенная
версия определяется официальным Git-тегом/commit и `hermes --version`, а не этой заглушкой metadata.
Его зависимости установлены через официальный `uv.lock`, с предусмотренными upstream overrides.
Окружения разделены; зависимости Ouroboros MCP 2 и Hermes не смешивались с основным Python.

23 навыка Pocock также добавлены в пользовательский `C:/Users/admin/.codex/skills/`.
Существующие `grill-me`/`grilling` сохранены, собственный `vanguard-build` добавлен отдельно.
Новые пользовательские навыки доступны со следующего сообщения. Для нового checkout достаточно
проектного каталога `.agents/skills/`; глобальная установка не обязательна.

## Фактические проверки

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

Hermes использует свой профиль с локальным провайдером LM Studio:

```powershell
./tools/hermes.ps1 --version
./tools/hermes.ps1 chat --provider lmstudio --model vanguard-local --toolsets file,terminal
.venv/Scripts/python.exe tools/demo.py --profile hermes --model vanguard-local
```

Измените `.tools/hermes-home/config.yaml`, если хотите другой постоянный model ID. Секреты не
копируются из других клиентов. Профиль ограничен 24 turns; worker включает только file/terminal.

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

Meta API не тестировался без ключа. Профиль `meta` подготовлен, собственный доступ/`META_API_KEY`
нужно настроить отдельно. Платные подписки, облачные машины и API-ключи не приобретались.

## Ouroboros и MCP

```powershell
./tools/ouroboros.ps1 --version
./tools/ouroboros.ps1 mcp serve --runtime codex --llm-backend codex
.tools/ouroboros-env/Scripts/python.exe tools/probe-ouroboros.py
```

Для подключения к MCP-клиенту используйте [mcp.servers.json](../integrations/mcp.servers.json).
Это сгенерированный файл для текущего пути. После переноса каталога выполните
`python tools/configure-integrations.py`. Файл не активирует сервер глобально во всех клиентах.
Наличие MCP handshake не устраняет ограничения shell у выбранного Codex runtime.

## Повторить установку

```powershell
./tools/bootstrap.ps1
./tools/bootstrap.ps1 -WithAgents
```

Нужны Git, uv, а для опционального standalone Codex — Node/npm. Основной набор фиксируется
в `uv.lock`, Hermes — в upstream `uv.lock` и commit, Ouroboros — отдельным requirements lock,
Codex — npm package-lock. Существующие профиль/ключи не перезаписываются.
Установка из сети требует времени; полные образы Docker и второй framework для SDD не нужны.
