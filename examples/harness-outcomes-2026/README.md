# План реализации: проверяемые результаты Vanguard

**План полностью подготовлен; исполнение не начато.** Дата: 1 декабря 2026 года.
30 небольших задач, шесть milestones, 16 критериев результата, отдельная контроллерская приёмка.
Профиль Luna пользователь подключает после подготовки плана; модель сейчас не выбиралась
и не запускалась. Этот bundle — переносимые планы текущего Vanguard, не созданный MCP job.

## Документы и точка продолжения

- [Спецификация](../../docs/specs/harness-outcomes-2026.md): AC-01..AC-16, публичные контракты,
  совместимость, ограничения и ответственность worker/controller.
- [Протокол приёмки](../../docs/harness-outcomes-2026-acceptance.md): G0..G6, команды,
  сценарии, негативные проверки и обязательные живые gates.
- [ADR](../../docs/adr-harness-outcomes-2026.md): архитектурные решения и отвергнутые альтернативы.
- [Roadmap JSON](roadmap.json): цель, зависимости milestones, task IDs и политика исполнения.
- [Состояние подготовки](planning-status.json) и [результат проверки плана](plan-validation.json).
- [Исходный snapshot](source-snapshot.json): HEAD, machine-readable Git status/worktrees,
  hashes видимых исходников и существующих незакоммиченных изменений.
- [Каталог 12 сценариев](scenarios.json) и [точные зависимости toolchain](toolchain.json).

Пути выше идут от этого каталога на два уровня вверх. Нормативные документы находятся в `docs/`
корня репозитория. При противоречии планов и spec работу остановить, исправление согласует
контроллер; worker не меняет ожидаемые результаты ради GREEN.

## Последовательность

```mermaid
flowchart LR
  G0[Подключённая Luna и чистый execution snapshot] --> M1[Способности и качество плана]
  M1 --> G1[Приёмка G1] --> M2[Evidence и scorecard]
  M2 --> G2[Приёмка G2] --> M3[Запуск приложения и UI]
  M3 --> G3[Реальный Edge: G3] --> M4[Настройка VS Code]
  M4 --> G4[Native UI: G4] --> M5[Handoff и deadline]
  M5 --> G5[Восстановление: G5] --> M6[Замеры и оптимизация]
  M6 --> G6[Независимая финальная приёмка]
```

| Этап | Задач | План | Что принимается |
|---|---:|---|---|
| M1 | 5 | [readiness](plans/m1-readiness.json) | Strict opt-in planning, capability admission, dirty-tree audit, CLI/MCP |
| M2 | 5 | [outcomes](plans/m2-outcomes.json) | Controller verdict, безопасные artifact pointers, timings и scorecard |
| M3 | 5 | [UI loop](plans/m3-ui-loop.json) | Owned app lifecycle, UI state/reload, keyboard, PNG, visual/a11y checks |
| M4 | 4 | [app config](plans/m4-app-config.json) | Intent/reconcile/rollback и реальный disposable VS Code profile |
| M5 | 7 | [continuation](plans/m5-continuation.json) | Semantic handoff, cancellable processes/adapters/lease wait, deadline и resume |
| M6 | 4 | [measure/release](plans/m6-measure-release.json) | 12-case benchmark, bounded check dedup, честное сравнение профилей и review |

Каждый следующий milestone начинается только от проверенной integration предыдущего.
Контроллер перезапускает controller process из принятого source, чтобы новые модули действительно
использовались; старый процесс автоматически не обновляется. Это описано в G0 протокола.

## Карточки работ

Точные prompt, inputs, writable paths, зависимости, acceptance и argv checks — в JSON-планах.
Все tasks имеют уникальные IDs, ≤5 writable files, 2–3 наблюдаемых результата и bounded budget hints.
Новые tests создаются самими tasks; их отсутствие сейчас не является результатом RED.

| ID | Малый результат |
|---|---|
| strict-plan-contract | outcomes-v1 validation при сохранении legacy |
| backend-capabilities | Отчёт реальных способностей effective route |
| capability-admission | Остановка несовместимой задачи до execution model call |
| readonly-audit | Dirty snapshot без изменения HEAD/index/source |
| readiness-surfaces | capabilities/audit через CLI/MCP |
| outcome-records | Версионированный результат по критерию |
| artifact-pointers | Проверенные hash/path/size локальных артефактов |
| controller-outcomes | Связь controller check → criterion → artifact → revision |
| stage-scorecard | Accepted outcomes, timings, retries и coverage |
| outcome-cli | Read-only outcomes/scorecard CLI/MCP |
| managed-local-app | Readiness и cleanup только owned app process |
| browser-evidence-actions | Bounded viewport/keyboard/PNG actions |
| settings-ui-fixture | Settings app с persistence и controlled faults |
| ui-acceptance-runner | Реальные state/visual/a11y outcomes |
| ui-evidence-integration | Сведение UI artifacts с controller acceptance |
| app-transaction-journal | Durable intent и unknown/reconcile semantics |
| vscode-settings-adapter | Только tabSize в disposable profile |
| app-config-cli | Публичный inspect/apply/verify/reconcile/rollback |
| vscode-live-pilot | Helper для reopen/read-back и external UI gate |
| semantic-handoff | Короткая передача состояния и честный continuation kind |
| cancellable-process-budget | Bounded owned subprocess cancellation |
| budget-envelope-contract | Совместимый optional deadline contract |
| adapter-cancellation | Remaining budget для local HTTP и opaque CLI |
| lease-wait-budget | Отмена bounded project lease wait |
| run-deadline-controller | Budget всего run и отсутствие нового dispatch после expiry |
| deadline-resume-surfaces | Бюджет не обнуляется при resume |
| paired-outcome-benchmark | Общие frozen inputs/oracles для baseline/candidate |
| same-revision-check-dedup | Reuse только immutable same-context checks |
| profile-comparison-report | Явное сравнение routes/workers без auto-default change |
| release-diagnostics-docs | Диагностика, документация и handoff контроллеру |

## Правила исполнения Luna

Начать с одного worker. Ориентир на задачу: 900 секунд, 24 turns, максимум две attempts;
вторая только после диагностики. В сегодняшнем runtime часть ограничений задаётся профилем
и контроллером; ignored JSON metadata не выдаётся за enforced budget. Полное deadline enforcement
реализуется M5. Новые plan fields проверяются M1 через strict fixtures; сами implementation
планы используют совместимый v1, чтобы ими можно было выполнить bootstrap.

Точное имя модели/provider/profile остаётся null до подключения пользователем. Имя Luna
не определяет tool availability: для implementation нужен worker с file/terminal инструментами.
Luna пишет код и запускает назначенные checks; реальные UI проверки выполняет контроллер.
Hermes не получает browser/CUA от назначения skill. Для tasks с HTML назначены только нужные
modern-web-guidance/accessibility skills; package installs контролирует coordinator.

Перед запуском G0 фиксирует состав source baseline. Существующие незакоммиченные правки основной
рабочей копии не stash/reset/commit. Bundle хранит исходный fingerprint, но не разрешает молча
включить чужие изменения. Если source изменился после планирования, нужен impact review.

Worker не меняет этот bundle, spec/ADR/acceptance или golden oracle. Controller владеет
Git commit/integration/recovery, независимыми reruns, holdout scenarios и финальным решением.
Shared source files имеют последовательное владение по DAG. Параллелизм=2 допускается только
после замера и для непересекающихся путей. Worktree — рабочая изоляция, не security sandbox.

## Как проверен сам план

Все шесть файлов проходят `vanguard validate`; дополнительно проверены AC coverage,
зависимости/ownership, references на будущие tests, наличие skills и readonly protection
планов/oracles. Результат — `plan-validation.json`. Source fingerprint до/после должен совпадать.

**Это не выполнение будущих tests.** Implementation, live model, Edge и native VS Code gates
сейчас имеют статус not_run. Успех JSON validation не доказывает работоспособность функций.
После каждого реального run продолжать по его `.vanguard/runs/<id>/state.json` и evidence.

## Что будет считаться завершением

AC-01..AC-16 выполнены, G1..G6 прошли контроллерскую проверку, есть exact commands/exits/artifacts,
spec/diff review и реальные UI/app сценарии. Benchmark отделяет fixtures от live model и считает
принятый результат/время/исправления человеком. Прирост скорости заранее не обещается; check
dedup остаётся off, если не подтверждён заданный порог. Непройденный live gate остаётся blocker.
Push/PR/deploy и автоматическая promotion skills/памяти в план не входят.
