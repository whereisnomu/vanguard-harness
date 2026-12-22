# Multi-chat coordination

Статус: реализовано, 29.11.2026.

## Политика

Несколько Codex/Hermes чатов могут работать над одним Git-проектом одновременно только через
controller Vanguard:

- планы с непересекающимися literal `paths` получают независимые project leases и работают
  параллельно;
- планы с пересекающимися `paths` не запускают worker одновременно, а очередь ждёт освобождения
  lease; для прямого Python API `coordination_wait_seconds=0` даёт немедленный понятный conflict;
- после ожидания controller повторно проверяет planning `HEAD` и чистоту проекта; устаревший plan
  останавливается, а не запускается на новой базе;
- общий пользовательский worktree не используется: каждый run создаёт свой integration/worktree;
- `src/` конфликтует с `src/app.py`, но не с `src2/`; ownership semantics совпадает с `contracts.py`;
- чужой run нельзя освободить: release требует `run_id` и уникального owner token.

CLI по умолчанию ждёт пересекающийся план до 24 часов. В MCP статус задачи показывает
`waiting`, владельцев и paths; `vanguard_coordination_status` показывает активные claims проекта.

## Жизненный цикл lease

```text
planned → waiting → active → released
                    ↘ blocked (bounded wait expired)
                    ↘ reclaimed (lease expired after crash)
```

Registry хранится локально в `.vanguard/coordination/<project-key>/claims.json`. Короткие
изменения registry защищены OS-level lock. Active claim содержит run, worktree, literal paths,
PID, heartbeat и `lease_until`. Живой runner продлевает heartbeat; после нормального завершения,
ошибки, паузы или interrupt lease освобождается. Если процесс упал, следующий claim удаляет
только просроченный lease.

Это coordination guard, а не OS sandbox: worktree не защищает от произвольного процесса,
внешнего сетевого эффекта или ручного изменения refs. Coordination также локальна для одной
установки Vanguard; два независимых Harness checkout должны использовать общий согласованный
registry, если они управляют одним проектом.

## Что это предотвращает

- два чата, одновременно меняющих один и тот же literal path;
- гонку между planning и созданием worker worktree;
- вечную блокировку после падения процесса;
- ошибочное освобождение lease чужим run;
- скрытое принятие конфликтного запуска как будто он безопасен.

## Что остаётся за пределами P0

При пересечении paths контроллер не пытается автоматически объединять смысловые изменения,
переписывать план или разрешать Git-конфликт. После bounded timeout MCP может requeue такой run
через `resume_task`; если HEAD/status изменились, потребуется новый plan. Динамические пути,
generated files, OS-level file locks и внешние deployments требуют отдельных controls.

Проверки: `tests/test_coordination.py`, runner integration/release tests и MCP catalog/status
tests. Основная приёмка остаётся `pytest`, `ruff`, demo и `git diff --check`.
