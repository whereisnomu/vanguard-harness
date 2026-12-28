# Приёмка ускорения Vanguard

**Приёмка заблокирована.** Сопоставимых запусков Codex нет. В evidence контроллера
есть результаты попыток отдельных задач разработки. Они не образуют пар baseline
и candidate. По ним нельзя установить изменение времени, токенов или доли приёмки.

## Наблюдения

[Исходная выборка](../benchmarks/agent-speed/baseline.json) снята на 7d9e908c.
[Сравнение](../benchmarks/agent-speed/comparison.json) снято в рабочей копии
063dcb34 с изменениями этого задания, Windows, Python 3.12.10, по пять повторов.
В файле сохранены отдельные наблюдения. Разброс означает максимум минус минимум.
Во время сравнения шёл pytest, поэтому времена ориентировочные. Только R1 имеет
историческую серию. Остальные пары сравнивают варианты на текущем коде.

| Требование | Тесты в tests/ | Что измерено без модели |
| --- | --- | --- |
| R1 | test_agent_speed_planning.py | feature с 3 до 1 плановой сессии, independent 2, chain 3. Медианы времени относительно базы изменились на −7,55, −5,41 и −10,92 мс соответственно. |
| R2 | test_agent_speed_checks.py | На двух файлах полный и выборочный промежуточный набор с одинаковым финалом заняли 3,434 и 3,082 с. Разброс первой серии 1,139 с. |
| R3 | test_agent_speed_search.py, test_agent_speed_contracts.py | Адресное чтение вернуло нужные строки, 466 вместо 996 байт. Проверены прежний CLI и сигнатуры. |
| R4 | test_agent_speed_context.py | Три вызова, три чтения, 1180 вместо 2988 байт, все полные результаты сохранены. |
| R5 | test_native_search.py, test_agent_speed_native.py | Совпали ответы с порядком и лимитом, диагностика UTF-8 и отказ за границей области. Проверен запуск без DLL. |
| R6 | test_agent_speed_scheduling.py | Два задания pytest последовательно и параллельно заняли 2,082 и 1,536 с без Git-интеграции. Автоматический параллелизм не увеличен. |
| R7 | test_agent_speed_metrics.py, test_agent_speed_acceptance.py | Проверены структура и отказы. Реальные sessions, usage, tool_calls, retries, accepted/tasks неизвестны. |

### Полный путь поиска

Холодный вызов включает новый процесс CLI, загрузку, чтение, поиск сигнатур
по 100 определениям queue и разбор JSON. Кеш ОС не очищался. После прогрева
измеряется search_code с преобразованием ответа в JSON и обратно. Обновление
включает перезапись файла и новое построение AST. Движки чередуются.

| Медиана / разброс, мс | Python | Rust |
| --- | --- | --- |
| Холодный | 426,34 / 22,08 | 421,88 / 24,38 |
| Прогретый | 2,381 / 1,531 | 2,465 / 0,202 |
| Обновление | 1,949 / 0,391 | 1,939 / 0,611 |

Выигрыш сверх разброса не подтверждён. auto использует Python даже при наличии
DLL. Для эксперимента VANGUARD_SEARCH_ENGINE=rust требует совместимую библиотеку.
При её отсутствии compare возвращает available=false, строгая проверка отклоняет
отсутствие сравнения. Python работает без Rust.

## Воспроизведение

Из корня с зависимостями разработки и локальным Rust выполните

```powershell
python tools/build_native_search.py --test
python -m pytest -q tests/test_agent_speed_native.py tests/test_agent_speed_acceptance.py tests/test_agent_speed_contracts.py
python tools/benchmark_agent_speed.py compare --scenario native
python tools/benchmark_agent_speed.py compare --scenario all
python tools/benchmark_agent_speed.py verify --require-codex --require-native-comparison
python -m pytest -q
python -m ruff check src tests tools
git diff --check
```

Контроллер передаёт очищенный JSON через --report (по умолчанию
.vanguard/agent-speed.json). Объекты baseline и candidate содержат revision
(полный OID базы и текущего HEAD), source=codex, automatic_parallelism=false,
engine=python, одинаковый config с profile=codex, model, объектом limits
и inputs из baseline.json. В samples для feature, independent и chain нужны
по пять наблюдений в одинаковом порядке. Каждое содержит уникальный run_id,
source=codex, seconds, check_seconds, sessions, input_tokens, cached_input_tokens,
output_tokens, tool_calls, retries, accepted, tasks и объект checks с успешными
pytest, ruff и всеми обязательными проверками исходного запуска. Неизвестные
значения оставляют null, строгий режим их отклоняет. Проверка доверяет экспорту
контроллера. Клиент сверяет run_id и происхождение с журналами. Успешная
валидация данных сама по себе не доказывает ускорение.

## Передача клиенту

Изменены выбор движка, инструмент замеров, тесты CLI и приёмки, документация
и очищенная выборка. Для отката клиент может вернуть эти файлы к 063dcb34
и явно задать VANGUARD_SEARCH_ENGINE=python перед перезапуском. До интеграции
нужны проверка человеком, успешный полный набор и парные свидетельства Codex.
Публикация и операции с историей остаются у клиента.

## Статус проверок

В песочнице использован доступный напрямую Python 3.12.10 с зависимостями
проектного окружения. Запуск через pythonw.exe окружения не дал результата.
После добавления каталогов pywin32 в пути импорта сбор тестов прошёл.

- Сборка release и два теста Cargo прошли. Пять тестов test_native_search.py прошли.
- Назначенные три файла pytest прошли, 13 тестов. Отдельно прошли 35 тестов
  поиска, контекста, планирования, метрик и контрактов и 8 тестов R2 и R6.
- Оба режима compare завершились успешно. Строгий verify отклонён с
  missing Codex evidence после успешного сравнения Rust.
- Ruff и git diff --check прошли.
- Полный pytest не прошёл. В отдельном запуске test_http_slow_drip_body_cannot_outlive_deadline
  занял 4,31 с при требуемом времени меньше 3 с. Лимит оставлен без изменений.
