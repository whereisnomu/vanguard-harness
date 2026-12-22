# Приёмка agent-evaluation Vanguard

Этот документ описывает независимую локальную проверку слоя оценки. Он не утверждает
качество модели и не заменяет пользовательскую приёмку результата.

## Границы доверия

`state.json`, worker evidence и JSON-манифесты находятся в общей рабочей файловой системе,
поэтому их происхождение помечается `unverified`. Worktree — это изоляция Git-рабочей копии,
но не защитная песочница. Итоговый verdict формируется текущим контроллером по собственным
вызовам и Git-снимкам; запись worker сама по себе не засчитывается.

## Обязательные сценарии

1. До worker существует манифест попытки с `run_id`, `task_id`, `attempt`, профилем и базовой
   ревизией.
2. RED, acceptance, integration и final имеют отдельные события; незавершённый вызов остаётся
   видимым как `incomplete` или `paused`.
3. Неуспешная проверка не может быть скрыта worker payload и сохраняет `code`/`timeout`.
4. Изменение индекса, HEAD или файлов во время acceptance/integration останавливает приёмку.
5. Resume продолжает ту же попытку после checkpoint; `retry-failed` создаёт новую попытку,
   не переписывая старую историю.
6. Старый `state.json` без evaluation-файлов возобновляется без миграции; новые наблюдения
   добавляются только когда контроллер реально проходит соответствующую фазу.
7. `vanguard evidence` выводит только allowlisted metadata. `evidence-replay` принимает
   только встроенные `git-diff-check` и `git-status`, не исполняет argv из манифеста и всегда
   возвращает `acceptance: not-authorized`.

## Запуск

```powershell
.venv/Scripts/python.exe -m pytest -q tests/test_agent_evaluation.py tests/test_evidence_cli.py
.venv/Scripts/python.exe -m pytest -q tests/test_runner.py tests/test_continuation.py
.venv/Scripts/ruff.exe check src tests tools
```

Исследовательские основания: claims C-016—C-021 и заметки в
`research/ai-engineering-stack-2026-2027/notes/agent-evaluation-*.md`.
