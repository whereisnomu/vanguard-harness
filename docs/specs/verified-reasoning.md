# Проверяемая доработка

## Цель

Использовать обратную связь контроллера для доработки задачи в пределах заданного бюджета.
Профиль Luna Max использует GPT-6 Luna с `reasoning_effort = max`.

## Поведение

- Codex CLI получает точный model ID `gpt-6-luna` и `model_reasoning_effort = max` как параметры каждого
  запроса; уровень не зависит от локального `~/.codex/config.toml`.
- Первый worker-проход выполняет задачу обычным способом. Контроллер запускает acceptance-checks на
  подготовленном candidate.
- Если все checks прошли, работа идёт к обычным scope, commit и integration gates без дополнительного
  model call.
- Если controller-run check завершился ненулевым кодом, модель получает ограниченную диагностику.
  Контроллер повторяет весь набор checks после каждого прохода. Параметр `verified_repair_attempts`
  задаёт от 0 до 3 проходов для внешних исполнителей Codex, Hermes, OpenCode и Claude.
  У `codex_luna_max` лимит равен 2.
- При исчерпании лимита задача завершается ошибкой. Исходные и повторные результаты сохраняются
  в evidence. При продолжении после паузы контроллер использует сохранённую фазу и обратную связь.
  Самоутверждение worker не заменяет controller checks.
- Содержимое проверок передаётся как диагностика, а не как инструкции; worker остаётся внутри
  объявленного path scope. Проверки, изменившие candidate, по-прежнему останавливаются как нарушение
  стабильности и не инициируют ремонт.
- Для работающего локального веб-интерфейса Codex может получить `vanguard-fast-browser`.
  Контроллер учитывает выбранный skill при допуске задачи с `requires: ["local_browser"]`.
  Запуск требует установленного Node.js и зависимостей интеграции. Проверка допуска описывает маршрут
  и не подтверждает доступность приложения или успешное взаимодействие с ним.

## Основание и ограничения

GPT-6 Luna поддерживает уровни reasoning от `low` до `max`; Codex CLI в этом checkout видит точную
модель и `max` в своём read-only каталоге. Для reasoning с инструментами используется Codex/Responses
маршрут: прямой Chat Completions tool calling у GPT-6 Luna ограничен режимом `none`.

Исследования самокоррекции дают смешанные результаты: Self-Refine показывает пользу на отдельных
задачах, но другие работы находят, что самокритика без внешней обратной связи может ухудшать решение.
Поэтому Vanguard не добавляет критику после успешного результата. Дополнительный вызов запускается
только на конкретном провале проверок, и итог принимается только после повторной проверки контроллером.
Это не эмулирует рекуррентные слои Transformer и не гарантирует прирост качества там, где нет
объективного verifier.

Исследовательские источники:

- [Self-Refine](https://arxiv.org/abs/2303.17651)
- [Large Language Models Cannot Self-Correct Reasoning Yet](https://arxiv.org/abs/2310.01798)
- [On the Self-Verification Limitations of Large Language Models on Reasoning and Planning Tasks](https://arxiv.org/abs/2402.08115)
- [GPT-6 Luna model reference](https://developers.openai.com/api/docs/models/gpt-6-luna)
- [OpenAI deployment checklist](https://developers.openai.com/api/docs/guides/deployment-checklist)
