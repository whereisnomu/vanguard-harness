# ADR: результат приложения, возможности worker и независимая приёмка

Дата: 2026-12-01. Статус: proposed для реализации по плану; runtime не изменён.

## Контекст

У Vanguard уже есть DAG, profiles, checkpoints, controller verification, evaluation manifests,
control plane и research evidence. Разрывы: backend capabilities не проверяются как контракт,
UI/app результат не имеет общего criterion binding, настройки приложения находятся вне Git,
opaque workers имеют другую наблюдаемость, а производительность целиком не измерена.

## Решения

1. Развивать существующий controller. Новые capabilities/outcomes/app_transactions/app_runtime
   скрывают отдельные глубокие границы, не добавляют scheduler или обязательную инфраструктуру.
2. Strict contract включать opt-in `plan_contract=outcomes-v1`; legacy планы/runs сохранить.
   Новые требования должны проверяться кодом до dispatch, а не только prompt-инструкцией.
3. Привязывать evidence к exact revision/attempt и controller verdict. Worker наблюдает;
   controller принимает. Изображение и модельное мнение дополняют state checks.
4. Не распространять browser на Hermes через случайный terminal скрипт. Возможности описываются
   effective route; изменение backend остаётся явным. CUA клиента — отдельная способность.
5. Начать с одноразового loopback settings app и disposable VS Code profile. Generic native
   GUI adapter и реестр всех приложений требуют отдельного выбора targets и доказательств.
6. Локальные данные/файлы, SQLite и JSON остаются достаточными; vector DB, fleet platform,
   learned routing и большая GUI не включаются без измеренного основания.
7. Риск повторного app side effect решать intent journal, read-back и compare-before-rollback.
   Git rollback не заявляется как восстановление внешнего приложения.
8. Сначала stage timings/baseline. Dedup checks ограничить неизменной candidate/context
   и opt-in repeatable checks; не кэшировать pass между разными revisions.

## Альтернативы и последствия

- Универсальный browser/native agent сразу: широкая совместимость обещается без доступного
  worker-инструмента и app-specific oracle. Отклонено в пользу одного реального пилота.
- Изменить legacy schema глобально: меньше ветвей кода, но ломает saved plans/resume.
  Отклонено; нужны compatibility tests и opt-in contract.
- Дать модели всю историю и tools: проще intake, но увеличивает контекст и шум. Выбран concise
  task handoff с точной provenance; нативные sessions используются только когда adapter их имеет.
- Сразу увеличить workers или выбрать модель автоматически: эффект неизвестен. Выбран paired
  эксперимент с frozen inputs и независимыми outcomes.

Новые модули и contracts увеличивают объём поддержки. Поэтому шесть gated milestones,
один исполнитель по умолчанию, минимум новых test dependencies, rollback через отключение opt-in
поведения. Непройденный live gate остаётся явным блокером и не маскируется fixture успехом.
