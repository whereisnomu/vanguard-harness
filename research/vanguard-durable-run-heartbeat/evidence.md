# Свидетельства waiting-worker-heartbeat

Изолированная рабочая копия: `C:/Users/admin/Desktop/projects/vanguard-harness/.vanguard/runs/1e22681e6f0f/workers/waiting-worker-heartbeat-2`. Начальный `git status --porcelain=v2 -z --branch` показал только заголовки ветки `vanguard/242313775014/waiting-worker-heartbeat-2` и HEAD `4409932dabe44b4e42a4311e953d2f98f3d6a88b`. Начальный снимок получен до добавления spec и теста.

## RED → GREEN

Точный argv focused test (JSON):

```json
["C:\\Users\\admin\\Desktop\\projects\\vanguard-harness\\.venv\\Scripts\\python.exe", "-m", "pytest", "-q", "tests/test_runner_heartbeat.py::test_waiting_worker_snapshots_at_5_and_10_seconds"]
```

- RED до изменения `runner.py`: exit 1, `1 failed in 4.56s`. Тест дошёл до assertions после успешной интеграции. `AssertionError: missing waiting_worker snapshots at virtual seconds 5 and 10`; фактически `[]` вместо `[(5, 'waiting_worker'), (10, 'waiting_worker')]`. Untimed fake wait освободил worker на 11-й виртуальной секунде, поэтому baseline не завис.
- GREEN после первой реализации: тот же argv, exit 0, `1 passed in 2.66s`. После ревью ожидание на таймаутах перенесено внутрь одного прохода планировщика, чтобы тик не приводил к дополнительному сохранению `state.json`. Итоговый повтор того же argv: exit 0, `1 passed in 3.16s`.
- Runner/continuation: точный argv из `checkpoint.json`, exit 0, `42 passed in 106.59s`.
- `git diff --check`: exit 0, нет вывода. Рабочий diff `runner.py` просмотрен; новые файлы остаются untracked.

## Наблюдаемое покрытие

- Реальные futures и временные Git-репозитории: каждый снимок имеет ожидаемые поля и UTC offset; два worker на тике 5, терминальный снимок короткой попытки перед снимком длинной на тике 10, далее короткая попытка не обновляется. Снимки находятся только в выделенной папке запуска. Немедленное завершение и исключение worker дают только `future_completed` с `sequence: 1`.
- При отказе атомарной замены на тике и при завершении старые байты и `mtime` сохраняются, временные файлы очищаются, неудачный тик не расходует sequence. Проверены сохранение результата и финальной интеграции при успехе и сохранение исходного исключения при ошибке worker.
- Synthetic E2E: `Orchestrator.execute` и реальный `LocalWorker` с локальным scripted client, реальные проверки и интеграция. Виртуальные часы прошли 120 секунд, worker удерживался до 121-й секунды. Получены 24 `waiting_worker` и `future_completed` с sequence 25. После разблокировки проверена смена контекстного окна; отдельные тесты проверили штатную паузу и `resume` в том же worktree/попытке при отсутствующем, испорченном и устаревшем снимке. Нет live backend или 120-секундного sleep. Это не подтверждает прогресс/качество модели и не заменяет отсутствующий исторический projection. Аудит `ff718bc01430` и его roadmap-only вывод не изменены.

## Передача контроллеру

Изменения находятся в указанном worktree: `src/vanguard/runner.py` виден в `git diff -- src/vanguard/runner.py`; новый `tests/test_runner_heartbeat.py` и три файла `research/vanguard-durable-run-heartbeat/` перечислены в `checkpoint.json`. Для просмотра новых файлов как diff используйте `git diff --no-index -- /dev/null <path>` для каждого (exit 1 означает наличие отличий). Ничего не staged, не закоммичено и не опубликовано. Перед ручной интеграцией: сверить HEAD и scope, включить все перечисленные новые файлы, повторить назначенные проверки и проверить дерево после интеграции. Коммит, merge и remote gates принадлежат контроллеру.

Полный pytest, ruff и `tools/demo.py` не запускались: финальная инструкция разрешает только три точных argv. Конфигурация pytest/ruff проверена в `pyproject.toml`; default-демо использует offline fixture, но пишет в `.vanguard/demo` и `.vanguard/runs` за пределами путей задачи. Пакеты не устанавливались. В этом сеансе `read_context` и `save_progress` не предоставлены; использованы артефакт запуска `../../SPEC.md` и локальный `checkpoint.json`.

## Controller recovery and integration

The first controller acceptance attempt ended with check 2 at `code=124` after 120.125 seconds, despite the worker report of 42 passing tests. A separate `retry_failed` attempt reproduced the same bounded-controller timeout (`code=124` at 120.156 seconds); neither failure changed the candidate or the original worktree. After inspecting both evidence files, the controller reran the exact 42-test set with a 300-second local bound: `42 passed in 174.05s`. It also ran the scoped Ruff check successfully. The controller committed the staged, allowlisted candidate as `1276432` and merged it into the dedicated integration worktree as `1e31f73`.

The post-merge integration set passed: `73 passed in 164.72s`; `git diff --check` and `git diff --cached --check` were clean. The integration worktree contains only the five allowlisted paths from the task and is clean after the merge commit. This recovery is recorded because the saved Vanguard task status remains `failed` for the original 120-second acceptance gate; the implementation result is accepted only on the independent controller evidence above.
