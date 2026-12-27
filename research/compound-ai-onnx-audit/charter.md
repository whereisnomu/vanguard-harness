# Research charter

## Primary question

Проведи полный внутренний технический аудит архитектуры vanguard-harness, skills, tools, системных промптов и вспомогательных скриптов. Найди кандидатов на ONNX микро-модели 5–100 МБ для CPU/8 ГБ VRAM, оцени текущие затраты, модели, вес и ожидаемое ускорение, выдели что оставить, предложи топ-3 и интерфейс onnx_runner.py. Только отчет и план, без удаления и изменения кода. Источники — локальный репозиторий и официальные карточки моделей/документация; оценки без замеров пометить как гипотезы.

## Scope and exclusions

- Scope: to be completed before source collection.
- Exclusions: to be completed before source collection.

## Completion criteria

- Each substantive conclusion is linked to one or more source records and a specific locator.
- Contradictory or missing evidence and unresolved questions are made explicit.
- A reviewer can trace the synthesis back through claims to sources.

## Research owner and start date

- Owner: user
- Started: 2026-12-20T23:47:49.483748+00:00

## Подтверждённые требования

- Тема: "Проведи полный внутренний технический аудит архитектуры vanguard-harness, skills, tools, системных промптов и вспомогательных скриптов."
- Область поиска: "Текущий репозиторий плюс официальные карточки Hugging Face, ONNX Runtime и авторов моделей, без ограничения по году."
- Критерии доверия к источникам: "Сверять функции с кодом, характеристики с первичными источниками, ускорение считать гипотезой до локального замера."

## Границы и приемка

Только чтение исходников, skills, промптов, tools, integrations и legacy; никаких изменений кода, установки моделей или запуска рабочих задач. Результат — карта узлов, отсев, условный ROI и проект интерфейса. Проверка — ссылки на файлы и символы, официальные карточки моделей; ускорение без замеров остается гипотезой. Предлагаемые пороги внедрения служат планом будущего эксперимента.
