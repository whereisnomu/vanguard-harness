# Память Honcho

SQLite включён по умолчанию. Для семантического поиска настройте `[memory]` в конфигурации
Vanguard и передайте учётные данные через названную переменную окружения. Адрес ниже
зарезервирован для демонстрации. В тестах его обслуживает синтетический транспорт.

```toml
[memory]
backend = "honcho"
honcho_base_url = "https://example.invalid"
honcho_workspace = "vanguard"
honcho_key_env = "VANGUARD_TEST_KEY"
honcho_projects = ['C:\work\project']
honcho_redact = ["internal-marker"]
```

`honcho_projects` принимает точные абсолютные пути проектов из вывода локального экспорта.
При отсутствии поля настройка применяется ко всем проектам этого экземпляра Vanguard,
каждому в отдельном workspace. HTTP разрешён для loopback. Opt-in разрешает передавать текст
поиска из CLI или заголовок задачи из runner. Настроенные литералы заменяются на `[redacted]`.
SQLite хранит указатели на evidence, а Honcho получает непрозрачные идентификаторы.

```powershell
vanguard memory status --repo C:\work\project
vanguard memory --repo C:\work\project --query "восстановление запуска"
vanguard memory --repo C:\work\project --export local-facts.json
```

Из локального экспорта возьмите значения `project` и `id`. Сохраните отдельный файл
`reviewed.json` с проверенными и отредактированными фрагментами. Пример одной записи:

```json
[
  {
    "project": "C:\\work\\project",
    "id": "fixture-run:restore",
    "export_content": "Восстановление запуска из контрольной точки прошло проверку."
  }
]
```

`migrate` сопоставляет каждую строку с локальным фактом, убирает его указатель на evidence
и помещает отредактированный фрагмент в SQLite. Редактирование также закрывает распространённые
формы записи учётных данных. При добавлении нового факта код может передать
отдельный одобренный текст через `Memory.put(..., export_content=...)`. Обычные факты runner
и одобренные уроки остаются в SQLite до отдельного отбора. Литералы в конфигурации дополняют
проверку фрагмента человеком.

```powershell
vanguard memory migrate --repo C:\work\project --from-export reviewed.json --dry-run
vanguard memory migrate --repo C:\work\project --from-export reviewed.json
vanguard memory flush --repo C:\work\project --dry-run
vanguard memory flush --repo C:\work\project
vanguard memory status --repo C:\work\project
vanguard memory retry --repo C:\work\project
```

Оба dry-run показывают операции без сетевых вызовов и изменения SQLite. `flush` обрабатывает
`pending`. Если текущая версия факта изменилась, старая запись получает статус `superseded`.
`retry` повторяет доставку `retryable` после сбоя до начала запроса записи и ищет подтверждение
для `uncertain` по идентификаторам сообщения. Пока подтверждение недоступно, запись остаётся
`uncertain` и требует сверки с сервисом. Просмотр ограничен пятью последними страницами
по 50 сообщений за вызов. `status` показывает сохранённый статус поиска и счётчики текущего
назначения без сетевой проверки. `unprobed` означает, что поиск ещё не проверял доступность.

Существующая команда `honcho-sync` обслуживает отдельный явный экспорт в указанную вручную
сессию. Для очереди и восстановления используйте `memory migrate`, `flush` и `retry`.
