# Подключение чатов и редакторов

## Определение клиента и провайдера

При вызове MCP Vanguard определяет Codex, OpenCode или Pi по имени из MCP `initialize`.
Если имя неизвестно, используется метка регистрации, затем косвенные признаки окружения.
При нескольких признаках окружения без метки клиент остаётся неизвестным. Имя MCP сообщается
самим клиентом и не подтверждает его подлинность.

Команда `vanguard connect codex|opencode|pi` также записывает в регистрацию MCP метку
`VANGUARD_CLIENT_HINT`. Если MCP сообщает общее имя, Vanguard использует эту метку перед признаками
окружения. При расхождении с распознанным именем MCP приоритет имеет имя, а ответ содержит
`hint_conflict`. Повторный `connect` обновляет совпадающую старую регистрацию. Чужие настройки
сохраняются. Для Codex с уже заданным блоком `env` метка может остаться незаписанной.

Для распознанного клиента Vanguard читает только поля модели и провайдера из пользовательских
настроек. В ответе они помечены `configured-default`: выбор в текущей сессии, профиль и настройки
проекта могут отличаться. Активную модель MCP обычно не сообщает. Для явного указания можно передать
серверу MCP переменные `VANGUARD_CLIENT_PROVIDER` и `VANGUARD_CLIENT_MODEL`. Они помечаются
`declared`. Ключи API, история и содержимое остальных настроек в отчёт не включаются.

Инструмент `vanguard_client_info` возвращает сведения без вызова модели. Команда
`vanguard client-info` использует только окружение процесса и пользовательские настройки, без MCP
рукопожатия. При подготовке задачи сведения сохраняются в `client-identity.json` рядом с планом и
доступны в `vanguard_task_status`. Они не меняют профиль исполнителя и не дают разрешений на запуск.

Запустите `Start Vanguard.cmd`. Если нет `.venv`, выполните в PowerShell из папки Vanguard
`.\tools\bootstrap.ps1` (нужен `uv` в `PATH`; не добавляйте `-WithAgents` для этого сценария).
Используйте `Connect Vanguard to Client.cmd` или `vanguard connect codex|opencode|pi` (один клиент
за вызов). Настройка не устанавливает и не авторизует клиент. Конфигурация и повторный запуск
проверяются на временных каталогах; наличие конфигурации не означает живое подключение клиента.

## Проверка

Выполните `vanguard connect check codex` из папки проекта; для остальных клиентов укажите
`opencode` или `pi`. Проверка не пишет конфиг и не вызывает инструменты:

- `executable` — найден ли исполняемый файл (`found` / `not-installed`), без проверки входа;
- `configuration` — совпадает ли пользовательская регистрация с локальным Vanguard
  (`registered`, `not-configured`, `conflict`, `unavailable`);
- `handshake` — реальное `initialize` и `tools/list` по локальному stdio, с проверкой наличия
  инструментов запуска и продолжения (`passed`, `failed`, `not-run`, `unavailable`).
  `handshake_scope: direct-stdio` означает проверку сервера, а не сеанса внутри клиента;
- `approval` — состояние правил в пользовательском файле, а не подтверждение показа диалога.
  Для Pi — `manual`: пользователь должен явно одобрить запуск или продолжение.

Перезапустите клиент и проверьте инструменты и подтверждение в нём. В Codex проверьте `/mcp`,
в OpenCode и Pi — список MCP в клиенте. Проверка Vanguard не подключает другие серверы.

## Codex Desktop и CLI

Из папки Vanguard один раз запустите `Connect Vanguard to Codex.cmd`. Скрипт использует существующий
Codex CLI и его локальную авторизацию, добавляет stdio MCP-сервер и устанавливает skill в
`%USERPROFILE%\.agents\skills\` вместе с коротким навыком `vg`. Существующие MCP-записи не меняются.
После установки полностью перезапустите Codex, затем откройте Git-проект и опишите задачу обычным
сообщением. Если приложение уже было запущено во время настройки, новые MCP-инструменты появятся
после перезапуска.

`connect codex` ставит только skills Vanguard. Дополнительные skills из проектного каталога
`.agents/skills/` можно проверить и установить в пользовательские папки Codex командой
`vanguard skills validate` и `vanguard skills install --client all` (`~/.agents/skills/` и
`~/.codex/skills/`). Существующие отличающиеся копии сохраняются; см. [SKILLS.md](SKILLS.md).

Пример:

> Изучи этот проект и подготовь план миграции на новый API. Сверь актуальные официальные источники,
> сохрани выводы и ссылки в `research/`, затем реализуй безопасный первый этап, проверь его и
> оставь понятный checkpoint.

Пользовательский запрос становится входом сохранённой спецификации. Планировщик сохраняет план и
маленькие зависимые задачи под `.vanguard/jobs/`; продолжительная работа и контрольные точки
остаются под `.vanguard/runs/`. Закрытие чата не останавливает запущенный процесс. Новый чат в том же
проекте может продолжить работу по ID или найти её через список активных задач.

Для OpenCode без явного профиля выбирается `opencode`. Для остальных клиентов используется
`default_profile` из конфигурации Vanguard. В поставляемом `harness.toml` это
`openai_compatible`, который требует доступного настроенного сервера модели.

Hermes устанавливается отдельно через `.\tools\bootstrap.ps1 -WithHermes` и выбирается
явно профилем `hermes`. Авторизация провайдера Hermes выполняется отдельно, секреты из Codex
не копируются. Установка CLI, готовность провайдера и авторизация проверяются раздельно.
Ouroboros доступен через `-WithOuroboros` как экспериментальная интеграция.

Для GPT Luna добавлены отдельные, не являющиеся default, профили `hermes_luna_5` и
`hermes_luna_6`. Они используют официальный Hermes provider `bedrock` и точные IDs
`openai.gpt-5.6-luna` / `openai.gpt-6-luna`. Это только готовый маршрут конфигурации: нужны AWS
credentials, регион, boto3/Bedrock support Hermes и IAM-доступ; отсутствие этих условий должно
классифицироваться как `provider-unavailable`. Профиль выбирается явно после review, например:

```powershell
vanguard plan --profile hermes_luna_5 --request-file request.md --repo C:/path/to/project --out plan.json
vanguard plan --profile hermes_luna_6 --request-file request.md --repo C:/path/to/project --out plan.json
```

Luna-профили не подменяют OpenAI Codex OAuth и не включаются автоматически. Сравнение моделей
проводится только на frozen tasks с одинаковыми fixture/prompt hashes и раздельными outcome-классами.

Если Bedrock не нужен, есть два non-Bedrock пути. Профили `hermes_luna_5_codex` и
`hermes_luna_6_codex` пробуют те же Luna IDs через уже выполненный `openai-codex` OAuth, но
являются candidate-only: Hermes должен увидеть эти IDs в каталоге аккаунта. Второй путь —
`openai-api` с отдельным `OPENAI_API_KEY`, если прямой API-каталог разрешает нужные модели. Ни один
вариант не доказывает доступность до bounded smoke-теста; при отсутствии ID результат должен быть
`provider-unavailable`, а не fallback на другую модель.

Клиент просит подтвердить запуск или продолжение. Высокий либо неоценённый риск показывается
в плане и требует явного согласия пользователя. Для Codex как исполнителя передайте
`profile="codex"` в `vanguard_prepare_task` или укажите `--profile codex` в CLI.
Этот профиль требует входа в Codex CLI через **Sign in with ChatGPT**. LM Studio выбирается
аналогично через `lmstudio`.

`vanguard_resume_task` использует сохранённую конфигурацию исполнителя. Если конфигурацию старого
запуска нельзя восстановить, передайте явный `profile`. CLI в этом случае требует `--profile`.
Тесты подменяют адаптеры и проверяют выбор маршрута, ошибку Hermes и продолжение работы.
Проверки этих переходов и сохранение конфигурации исполнителя опираются на выводы C-002 и C-007
о проверке состояния и происхождении результатов. [Реестр claims](../research/ai-engineering-stack-2026-2027/claims.jsonl),
[заметка по артефактам Vanguard](../research/ai-engineering-stack-2026-2027/notes/agent-evaluation-vanguard-gap-2026.md).

Прямая команда, если удобнее терминал:

```text
vanguard connect codex
```

Для автоматического выбора Vanguard в новых чатах включите глобальные инструкции
Codex при подключении

```powershell
.venv/Scripts/python.exe -m vanguard.cli connect codex --auto-route
```

Для установленного пакета с этой опцией доступна команда `vanguard connect codex --auto-route`.
Используйте окружение Python, зарегистрированное для MCP, если подключения отличаются.

Команда добавляет управляемый блок в `~/.codex/AGENTS.md` или в существующий
`AGENTS.override.md`. При заданном `CODEX_HOME` используется этот каталог.
Остальные инструкции сохраняются. Повторный запуск обновляет только блок Vanguard.
После перезапуска Codex описывайте результат обычными словами. Для многошаговой работы
в Git-проекте инструкции рекомендуют Vanguard MCP, для длительного исследования
используется `vanguard-research`. Короткие вопросы и правки остаются в чате.
В Codex маршрутизация предпочитает профиль `codex`, если он настроен и пользователь
или проект не выбрали другой профиль.
Выбор делает модель по инструкциям, поэтому вызов инструмента не гарантирован.
Проверяйте фактические вызовы Vanguard в чате. Правила проекта и подтверждения
действий продолжают действовать.

### Каталог возможностей в Codex

После перезапуска попросите «Покажи возможности Vanguard» или вызовите
`vanguard_workflows`. Каталог связывает навыки с инструментами и отмечает возможности,
которые доступны только в CLI или в отдельном worker.

| Возможность | Вход MCP |
|---|---|
| Многошаговая разработка | `vanguard_prepare_task`, затем `vanguard_run_task` |
| Vanguard Build | `vanguard_build_prepare`, затем обычная проверка и запуск |
| Vanguard Research | `vanguard_research_init`, `vanguard_research_status`, `vanguard_research_validate` |
| AI Analyzer | `vanguard_analyze_project` |
| Документы | `vanguard_document_render` |
| Формализация | `vanguard_formalize` |
| Сессии, проверка и мониторинг | `vanguard_sessions_*`, `vanguard_*_report`, `vanguard_monitor_*` |

Build использует тот же intake и подтверждения, что и обычная подготовка задачи.
Research сохраняет материалы в проекте. AI Analyzer выполняет ограниченный статический
анализ. Fast Browser требует отдельно включённого Codex worker с `browser_batch`.
Установка CLI, изменение настроек и публикация сохраняют собственные правила разрешений.

## OpenCode

```text
vanguard connect opencode
```

Команда объединяет MCP-конфигурацию со свободным пользовательским JSON-конфигом в
`~/.config/opencode/opencode.json`, добавляет подтверждение инструментов запуска/продолжения и
устанавливает тот же skill в `~/.agents/skills/`. Другие настройки и MCP-серверы сохраняются.

OpenCode CLI определяется в порядке: `PATH`, абсолютный путь из `VANGUARD_OPENCODE_EXE`, затем
Windows Desktop `%LOCALAPPDATA%/Programs/ai.opencode.desktop/resources/opencode-cli.exe`.
Переменная окружения должна содержать один путь к существующему `.exe`, без кавычек, аргументов и
командной строки. Неверный override не переключается молча на другой бинарник. Проверка
`vanguard connect check opencode` показывает источник выбора; она не меняет конфиг и не меняет
регистрацию клиента.

Текущий JSONC-конфиг не перезаписывается: команда остановится и сохранит комментарии. Для него
добавьте блок вручную:

```jsonc
{
  "mcp": {
    "servers": {
      "vanguard": {
        "type": "local",
        "command": ["ABSOLUTE_PATH_TO_VANGUARD_PYTHON", "-m", "vanguard.mcp_server"],
        "cwd": "ABSOLUTE_PATH_TO_VANGUARD",
        "protocol": "legacy",
        "codemode": false
      }
    }
  },
  "permissions": [
    { "action": "vanguard_vanguard_run_task", "resource": "*", "effect": "ask" },
    { "action": "vanguard_vanguard_resume_task", "resource": "*", "effect": "ask" }
  ]
}
```

Для другого MCP-клиента запустите тот же модуль как локальный stdio-процесс:
`<python из окружения Vanguard> -m vanguard.mcp_server`. Установите
`.agents/skills/vanguard-orchestrator` в общую папку skills клиента и настройте у него подтверждение
для `vanguard_run_task` и `vanguard_resume_task`.

## Pi

`vanguard connect pi` регистрирует локальный stdio в `~/.pi/agent/mcp.json` (или в каталоге
`PI_CODING_AGENT_DIR`) и использует тот же `~/.agents/skills/vanguard-orchestrator`. Нужна версия Pi
со встроенным MCP. При отличающейся записи `vanguard` настройка не перезаписывает её.
Проектный `.pi/mcp.json` не меняется: Pi читает его после предоставления доверия, и проектная
запись может переопределить пользовательскую. При наличии проектного файла проверка из проекта
не заявляет успешное рукопожатие; проверьте доверие и активный сервер в Pi. Vanguard не меняет
доверие и не подтверждает запуск автоматически. См. [Pi MCP](https://docs.pi.dev/latest/mcp) и
[Pi Skills](https://docs.pi.dev/latest/skills).

## История сессий

Из папки нужного Git-проекта выполните:

```text
vanguard sessions list --client codex
vanguard sessions search --client all --query migration
vanguard sessions search --client all --query endpoint --all-projects
vanguard sessions search --client opencode --query retry --content --repo .
```

Список и поиск без `--content` читают только ограниченные метаданные. `--all-projects` расширяет
только metadata mode и не загружает историю других проектов. Content search требует явного `--repo`
и открывает только текущий выбранный Git-проект; его нельзя объединить с `--all-projects`. Лимит —
40 сессий на источник и 160 на вызов. `status: partial` вместе с `sources.*.incomplete_reasons`
показывает недоступный/неподдерживаемый адаптер, ошибку и достигнутый лимит. Поиск работает в
памяти и не создаёт индекс.

Выберите ID из списка и явно запросите короткий просмотр или локальный handoff-предпросмотр:

```powershell
vanguard sessions show --client codex --id codex:THREAD_ID --repo .
vanguard sessions handoff --client codex --id codex:THREAD_ID --repo . --task "Продолжить задачу"
vanguard sessions import --client opencode --id opencode:SESSION_ID --repo . --task Продолжить
```

Проверяемые источники: локальные задания Harness, Codex App Server JSON-RPC, OpenCode ACP
`session/list` плюс экспорт строго выбранного ID и Pi session JSONL версий 1–3. История не
возобновляется, источники не меняются, фонового сканирования, сетевых запросов и вызова модели нет.
Выдержки ограничены по размеру и помечены как недоверенный текст; удаление секретов — best-effort.
Перед переносом сначала проверьте содержимое. `sessions import` — CLI-only: команда показывает точный
ограниченный JSON-payload, затем требует одноразовый challenge, включающий короткий хеш payload и
случайный nonce. Только совпавший ввод вызывает `prepare_task` один раз; источник не меняется,
созданный план остаётся в статусе planned и не запускается. Прямой вызов MCP `vanguard_prepare_task`
остаётся отдельным инструментом с его обычным review; MCP-сессии не имеют инструмента handoff-import.
MCP handoff только показывает preview.

## Что агент использует

MCP предоставляет инструменты для статуса Git-проекта, подготовки плана, запуска и продолжения
durable-задачи, а также создания, проверки и просмотра исследовательских workspace. Полное
содержимое файлов и журналы остаются в проекте/каталоге Vanguard; MCP отвечает коротким JSON.
Обычный простой коммит или небольшое исправление может идти через стандартный workflow клиента,
а skill направляет многошаговое исследование и разработку в Vanguard.

Для задач, которым нужны инструменты сторонних приложений, установлен project-scoped skill
`cli-anything`. Он направляет Codex к CLI-Hub для поиска agent-native команд и к полной upstream
методологии для создания собственной CLI-оболочки. Пакеты ставятся отдельно в `.vanguard` целевого
Git-проекта, а не в системный Python. См. [CLI-Anything](CLI-ANYTHING.md).

В Codex-чате можно запросить usage отчёт через `vanguard_usage_report(repo_path, task_id)`.
Он ограничен run папкой Vanguard и сверяет project root задачи и запуска. Профиль `codex` показывает
только сохранённые counters, которые вернул Codex CLI; это не измеритель квоты ChatGPT Plus. Прямая
команда `vanguard usage <run_dir>` остаётся CLI fallback.

Подключение работает через stdio на локальной машине; открытый сетевой порт не нужен. В Codex
используется конфигурация `codex mcp add`, а пользовательские skills обнаруживаются из
`~/.agents/skills`. В OpenCode локальный MCP задаётся массивом команды, skills поддерживают
`~/.agents/skills`, а подтверждения MCP-инструментов настраиваются упорядоченными permission rules.

После прямого запуска Vanguard можно посмотреть доступную телеметрию:

```text
vanguard usage <run_dir>
```

Отчёт показывает local/OpenAI-compatible вызовы и usage events Codex CLI раздельно, включая число
сохранённых worker attempts, input/cached-input/output tokens, если CLI их сообщил. Cached tokens
остаются частью сообщённого input. Это не отображение официальной квоты ChatGPT Plus и не денежная
оценка; недостающие события показываются как неизвестные, а не как нулевой расход.

Официальные документы: [Codex MCP](https://developers.openai.com/codex/mcp/),
[Codex Skills](https://developers.openai.com/codex/skills/),
[OpenCode MCP](https://opencode.ai/docs/mcp-servers),
[OpenCode Skills](https://opencode.ai/docs/skills),
[OpenCode permissions](https://opencode.ai/docs/permissions/).

## Несколько чатов в одном проекте

Подключите каждый клиент к обновлённому Vanguard и укажите один Git-проект. В начале работы запросите `vanguard_project_view` с `repo_path`. Карточки показывают зарегистрированные запуски, задачи, зависимости, пути, аренды и ссылки на свидетельства. Конфигурация модели помечена как настройка исполнителя. Имя клиента и его текущая модель могут отличаться.

Для обновлений вызывайте `vanguard_project_events` и передавайте возвращённый `cursor` при следующем запросе, в том числе после переподключения. События доступны по мере записи. Порядок сохраняется внутри каждого запуска. Полных переписок и аргументов инструментов в ленте нет. Действия чата вне Vanguard в ней не появляются.

Те же операции доступны из CLI с путём к проекту

```powershell
vanguard project-view --repo "C:\work\project"
vanguard project-events --repo "C:\work\project" --limit 50
vanguard project-events --repo "C:\work\project" --cursor "<cursor>"
```

Для одного исполнителя оставьте стандартное число workers. Для нескольких независимых задач укажите зависимости и буквальные пути в плане. Vanguard сериализует пересекающиеся пути. Для двух самостоятельных завершённых запусков с общей базой можно запросить `vanguard_project_integrate` или выполнить

```powershell
vanguard project-integrate --repo "C:\work\project" --runs <run-id-1> <run-id-2>
```

Команда создаёт отдельную рабочую копию, объединяет коммиты и запускает проверки сохранённых планов. При успехе ответ содержит `verified`, путь и commit. При конфликте или ошибке проверок ответ содержит `blocked` и код причины. Изучите отчёт и рабочую копию перед переносом результата в целевую ветку по обычной процедуре Git. Для переноса используйте действующую политику проверки и разрешений проекта.

При `stale_base` подготовьте задачу от новой базы. При `external_edit` сохраните и изучите внешнюю правку. При `acceptance_failed` изучите совместимость задач и исправьте план или код. Для продолжения приостановленного запуска используйте штатный resume и исходный план.

Перед обновлением остановите старые клиенты Vanguard. Общая аренда хранится в Git common directory. Она координирует только клиентов, которые используют этот механизм. Отдельные клоны и другие машины не синхронизируются. Подробнее в [спецификации](specs/multi-client-coordination.md).

## Автоматические цели

Включите обработчик для выбранного Git-проекта. Команды используют конфигурацию
Vanguard, найденную текущим CLI. При необходимости передайте `--config` перед
`connect` и используйте ту же конфигурацию для MCP.

```powershell
vanguard connect codex --auto-goal --repo "C:\work\project" --preview
vanguard connect codex --auto-goal --repo "C:\work\project" --install
vanguard connect opencode --auto-goal --repo "C:\work\project" --install
vanguard connect pi --auto-goal --repo "C:\work\project" --install
vanguard connect codex --auto-goal --repo "C:\work\project" --status
vanguard connect codex --auto-goal --repo "C:\work\project" --remove
```

Перезагрузите оболочку и проверьте её доверие к проектному обработчику.
После отправки запроса найдите ID в контексте агента и проверьте его через
`vanguard goal show <id> --repo <root>`. Установка сохраняет сторонние
обработчики и отказывается перезаписывать изменённые файлы Vanguard.
Для OpenCode 2 обработчик добавляет короткое указание в текст сообщения при
приёме. Исходный запрос находится перед маркером Vanguard.

Без обработчика вызовите `vanguard_goal_start(repo_path, request)`, затем
передайте ID в `vanguard_prepare_task`, `vanguard_build_prepare` или
`vanguard_research_init`. При уточнении передавайте только `intake_id` и
`answers`. Для CLI используйте `vanguard goal start --repo <root> --request-file
<file>` и `vanguard plan --goal-id <id> ...`. Для других оболочек эти команды
можно вызвать из их обработчика отправки сообщения. Подробности и ограничения
описаны в [жизненном цикле целей](specs/goal-lifecycle.md).
Для произвольного CLI доступен `vanguard goal exec --repo <root> --request-file
<file> --stdin-prompt -- <command>`, который передаёт цель через stdin и переменные
окружения. Уберите `--stdin-prompt` для интерактивного ввода.
