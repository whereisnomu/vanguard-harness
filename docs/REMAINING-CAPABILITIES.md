# Дополнительные возможности Vanguard

## Наблюдаемость и ревью

Запускайте с `VANGUARD_CONTROL_PLANE=1`, чтобы новые запуски сохраняли журнал dispatch.
Для сохранённого запуска доступны команды

```powershell
vanguard trace <run-dir>
vanguard trace <run-dir> --format otlp
vanguard step-review add <run-dir> --step <correlation_id> --author reviewer --comment "Проверить результат"
vanguard step-review list <run-dir>
vanguard step-review export <run-dir> --out review.json
vanguard step-review inspect review.json
vanguard monitor --repo . --count 0 --decisions-only
```

Первая команда показывает известную стоимость, токены и идентификаторы шагов. Неизвестная
стоимость остаётся `null`. OTLP JSON выводится локально, сетевой экспорт не выполняется.
Старые и незавершённые записи могут не иметь длительности. Комментарии привязаны к хешу
записи шага. Имя автора указывается вручную и не подтверждает личность. Комментарии
редактируются по известным шаблонам секретов, поэтому перед передачей файла нужен просмотр.
MCP предоставляет `vanguard_trace_report` и `vanguard_step_reviews` для выбранного проекта.

## Проверки и шаблоны

```powershell
vanguard red-team
vanguard health-check http://127.0.0.1:8080/health --text ready
vanguard code-audit --repo .
vanguard docs-check --repo .
vanguard templates list
vanguard templates show bugfix
```

Red-team использует программного worker и временные файлы. Проверка не измеряет устойчивость
живой модели к инъекциям. Health-check принимает loopback HTTP(S) и не следует перенаправлениям.
Аудит Python выдаёт кандидатов для ручной проверки, поскольку динамические ссылки могут
быть невидимы. Проверка Markdown охватывает локальные ссылки на файлы, без проверки смысла
и якорей. `docs-check` возвращает ненулевой код при битых ссылках.

## Модель и бюджеты

Пример настроек доверенного `harness.toml`

```toml
[profiles.lmstudio]
backend = "local"
base_url = "http://127.0.0.1:1234/v1"
model = "primary-model"
seed = 42

[profiles.lmstudio.fallback]
base_url = "http://127.0.0.1:1235/v1"
model = "backup-model"
# key_env = "BACKUP_API_TOKEN"

[execution_budget.role_max_steps]
researcher = 30
implementer = 100
reviewer = 25

[continuation.handoff]
recent_actions = 8
recent_failures = 6
observed_files = 24
```

Резервный endpoint включается только явной настройкой. Он ограничен loopback, не следует
перенаправлениям и не использует прокси. Переключение происходит при HTTP 429, 502, 503 или
504. Таймаут и неоднозначный исход запроса не запускают повтор. При неизвестной стоимости
действующий денежный бюджет может остановить следующий вызов. Политика данных проверяет
также резервную границу. Seed и fingerprint зависят от поддержки API.

Бюджеты ролей учитывают запуск worker и вызовы модели и инструментов встроенного worker.
Проверки контроллера учитываются в общем бюджете. Счётчики сохраняются при resume.
Ограничения handoff определяют объём недавних наблюдений. Решения, открытые вопросы и
ссылка на спецификацию сохраняются. Архивное окно можно прочитать через
`read_context(document="window", window=N)`. Изменения файлов при этом сохраняются.

В задаче плана можно указать `risk_review` с полями `risk`, `human_gate_required`,
`threats` и `controls`. Высокий риск и обязательное решение человека требуют описания
угроз и повышают общий gate.

## Перенос истории

```powershell
vanguard sessions bundle-export --client pi --id pi:SESSION_ID --repo . --out handoff.json
vanguard sessions bundle-inspect handoff.json
vanguard sessions bundle-import handoff.json --repo . --task "Продолжить работу"
```

Пакет содержит ограниченные фрагменты истории с попыткой удаления секретов. Просмотрите файл
перед переносом. SHA-256 обнаруживает изменение содержимого и не удостоверяет автора. Импорт
требует интерактивного подтверждения, создаёт только план и не запускает worker.
