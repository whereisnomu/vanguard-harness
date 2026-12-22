# Безопасность skills

Skills — это исполняемая для модели политика: их текст, supporting-файлы и скрипты могут менять
решения агента, хотя сами по себе не являются разрешением на новые действия. Поэтому Vanguard
проверяет выбранный skill до передачи его текста worker-у.

## Локальный аудит

Сканер читает файлы как данные. Он не импортирует, не запускает, не следует symlink и не отправляет
содержимое модели или внешнему сервису. Отчёт не является sandbox и не доказывает безопасность.

```powershell
.venv/Scripts/vanguard.exe skills audit --root .agents/skills
.venv/Scripts/vanguard.exe skills audit --root .agents/skills --skill vanguard-orchestrator --strict
.venv/Scripts/vanguard.exe skills gate --root .agents/skills --skill clear-prose
```

JSON-контракт содержит `status`, список skill-отчётов, digest bundle и line-addressed findings с
`category`, `severity`, `confidence`, `path` и `line`. Критические совпадения с высокой уверенностью
блокируют загрузку выбранного skill. `--strict` дополнительно блокирует high findings. Защитный
пример инъекции может остаться в статусе `review`: сканер сохраняет сигнал, но снижает confidence,
если строка явно описывает недоверенный текст как данные.

`skills gate` — install/use gate: он всегда строгий и возвращает ненулевой код для любого `review` или
`blocked` статуса. `skills audit` удобен для инвентаризации и допускает информационные сигналы.

Аудит не считается успешной проверкой только по exit code: перед установкой всё равно нужно
проверить provenance, license, bundled scripts, requested permissions и фактический scope задачи.
Не добавляйте skill в рабочую задачу целиком «для удобства»; выбирайте его по routing-таблице.

## NVIDIA reference

NVIDIA `SkillSpector` — отдельный статический security scanner для agent skills; `SkillEvaluator`
добавляет quality gates и live evaluation. Vanguard не устанавливает их автоматически: внешний код
сначала проходит этот локальный аудит, проверку источника и отдельное одобрение точного package/source.
Эти инструменты дополняют локальный контур, но не превращают skill в доверенный код.

## Речь и humanization

`clear-prose` — локальный task-scoped skill для пользовательских ответов и handoff. Он управляет
только формой текста: результат сначала, ясные глаголы, меньше ритуальных фраз, сохранение фактов и
неопределённости. Он не может менять безопасность, полномочия, approval gates или спецификацию.
Внешние humanizer skills не устанавливаются автоматически: их собственные инструкции тоже являются
неподтверждённым входом и сначала проходят `skills audit`.
