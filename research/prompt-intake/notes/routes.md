# Маршруты до изменения
Локальная база 0c240a830aad388181ea3d3fff2ab0eb84db2d67. Поиск rg в src/vanguard, tools, cmd и ps1.
- MCP prepare_task, launcher.menu и Desktop.prepare выбирают профиль до launcher.prepare_request. Discovery фиксирует запись файла. CLI plan идёт прямо в agents.make_plan.
- research.init_workspace принимает сырой вопрос из трёх клиентов. Desktop.create_research сразу коммитит результат.
- client_sessions.confirmed_handoff_import и session_bundle.import_bundle помечают ответ planned без проверки. Отделить target_task от prior_session и сохранить подтверждённые байты.
- steering.enqueue передаёт уточнение LocalWorker. Templates содержат незаполненные поля. Готовые run/resume работают по другому контракту.
- Инструкции клиента дублируются в assets/skills. Внешние обёртки Hermes и Ouroboros сами запускают сторонние CLI.
