# UI, UX и продуктовые skills

Статус: включены в шаблон Vanguard 0.8.0, 28.11.2026.

Skills лежат в `.agents/skills/`; это инструкции для агента, а не плагины с отдельными
разрешениями. Планировщик назначает их только подходящим задачам, исполнитель получает текст
только выбранных skills. Полный каталог не подмешивается в каждый запрос.

| Skill | Назначать, когда | Не назначать, когда |
|---|---|---|
| `product-discovery` | Нужны внешние свидетельства, stakeholder map/interview или проверка неизвестной потребности | Пользователь уже ясно описал свою задачу; не задавать обязательные вопросы ради процесса |
| `product-methodology` | Нужно выбрать приоритет или границы по уже проверенным свидетельствам | Обычная локальная правка с известным результатом |
| `product-design-and-ux` | Проектируются потоки, состояния, восстановление, контроль человека, UX для AI или передача в разработку | Только визуальная полировка без изменения поведения |
| `frontend-design` | Строится или меняется пользовательский интерфейс и нужны целостные визуальные решения | Backend, исследование или внутренний алгоритм без интерфейса |
| `web-accessibility` | Web-интерфейс требует семантики, клавиатуры/focus или проверки по WCAG | Нативный интерфейс без web-стека; не заявлять WCAG-соответствие по одному heuristic review |
| `clear-prose` | Пишется пользовательский ответ, handoff или проектная заметка | Код, безопасность, полномочия или acceptance criteria; skill не меняет их |

Для конкретной задачи обычно достаточно одного или двух skills. Исследовательским worker по-прежнему
автоматически назначается `vanguard-research`. Задачи интерфейса могут дополнительно получать
`modern-web-guidance` и `vanguard-fast-browser` только по их существующим узким условиям.

`clear-prose` назначается только для пользовательского текста, handoff и проектных заметок. Он меняет
форму ответа, но не полномочия, безопасность, acceptance criteria или approval gates. Перед загрузкой
выбранные skills проходят локальный read-only security audit; полный каталог не подмешивается в запрос.

Для UI-задачи фиксируйте пользовательскую цель, существующие решения и критерии проверки
в спецификации или в `task.ui_context`. Поле задачи передаётся исполнителю в XML. Оно необязательно
для задач без интерфейса. Рекомендации и источники приведены в [разборе](AI-UI-REVIEW.md).

## Хранилище и контекст

Долгая история работы остаётся в job-артефактах и Git-проекте. UI строит список чатов из
`.vanguard/jobs/<job-id>/request.md`, `plan.json`, `lifecycle.json` и `progress.log`, а checkpoint
читает из `.vanguard/runs/<job-id>/state.json`. В память Codex не загружаются все прошлые запросы и
логи. Новая задача получает актуальные файлы выбранного Git-проекта и собственную спецификацию.
Приостановленная задача продолжает прежний checkpoint.

Папка проекта выбирается один раз и запоминается вместе с несколькими недавними проектами. Агент
сам использует репозиторий и его Git-файлы; вручную перечислять ссылки на файлы не нужно. План
остаётся отдельным review-gate перед запуском.

## Происхождение

Каждый upstream skill закреплён по commit и содержит `PROVENANCE.md` и файл лицензии.
Источники не запускают скрипты и не подключают новые API. Product-навыки локально адаптированы
к уже установленным Vanguard workflows; исходные методы и supporting references сохранены.

- [Anthropic `frontend-design`](https://github.com/anthropics/skills/tree/e4bb5d960d87126ff3b3a8af1a104b7db67560ba/skills/frontend-design), Apache-2.0.
- [Magnus Hedemark `product-design-and-ux`](https://github.com/magnus919/agent-skills/tree/0f83b91d44d692a665b6f487c4f60fac07e632cb/product-design-and-ux), MIT.
- [Magnus Hedemark `product-discovery`](https://github.com/magnus919/agent-skills/tree/0f83b91d44d692a665b6f487c4f60fac07e632cb/product-discovery), MIT.
- [Magnus Hedemark `product-methodology`](https://github.com/magnus919/agent-skills/tree/0f83b91d44d692a665b6f487c4f60fac07e632cb/product-methodology), MIT.
- [Magnus Hedemark `web-accessibility`](https://github.com/magnus919/agent-skills/tree/0f83b91d44d692a665b6f487c4f60fac07e632cb/web-accessibility), MIT.

Контрольные суммы, локальные изменения и лицензии фиксируются рядом с каждым skill.
