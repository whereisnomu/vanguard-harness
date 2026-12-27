# Skills ecosystem

Skill — это папка с файлом `SKILL.md`. Файл начинается с небольшого front matter
(`name`, `description`) и содержит инструкции для агента. Skill не даёт новых прав и не
запускает код. Планировщик Vanguard назначает skills только подходящим задачам, а worker
получает текст только выбранных skills.

## Каталог

| Источник | Что содержит |
|---|---|
| `.agents/skills/` в checkout | Полный проектный каталог (Vanguard, UI/UX, Pocock, CLI-Anything и др.) |
| `src/vanguard/assets/skills/` в wheel | Skills Vanguard, `vg` и выбранные навыки Matt Pocock |

`vanguard paths` печатает активный каталог skills. `vanguard skills validate` проверяет весь
каталог: front matter, совпадение `name` с именем папки и ограничение размера.

Маршрутизация по задачам:

- Vanguard workflow: `vanguard-intake`, `vanguard-orchestrator`, короткий вход `vg`, `vanguard-build`,
  `vanguard-research`, `vanguard-fast-browser`.
- Продукт и интерфейс: `product-discovery`, `product-methodology`, `product-design-and-ux`,
  `frontend-design`, `web-accessibility` — см. [UI-UX-SKILLS.md](UI-UX-SKILLS.md).
- Web-задачи: `modern-web-guidance` (только HTML/CSS/клиентский JS).
- Прикладные CLI: `cli-anything` — см. [CLI-ANYTHING.md](CLI-ANYTHING.md).
- Инженерные навыки Matt Pocock: `tdd`, `code-review`, `diagnosing-bugs` и др.
- Исследование и письмо: `research`, `writing-for-agents`, `to-spec`, `to-tickets`.

Формализация запускается первой. Для разработки применяется последовательность
`grill-with-docs` (`domain-modeling`, `grilling`) → `to-spec` → `to-tickets` →
`implement` в отдельной сессии на тикет → `implement-spec`. Подробности и
ограничения бюджета контекста описаны в [спецификации](specs/intake-and-context-budget.md).

Полный каталог не подмешивается в каждый запрос. Обычно хватает одного-двух skills на задачу.

## Команды

```text
vanguard skills list [--source DIR] [--home DIR]
vanguard skills validate [names...] [--source DIR]
vanguard skills install [names...] [--client agents|codex|all] [--replace]
```

- `list` — показывает каталог, описание каждого skill, ошибки проверки и состояние установки:
  `same`, `different` или `missing`.
- `validate` — проверяет front matter и размер; код возврата 1, если есть ошибки.
- `install` — копирует skills из каталога. По умолчанию ставит все валидные skills в оба
  пользовательских каталога:
  - `agents` → `~/.agents/skills/` — общий каталог для Codex, OpenCode и Pi;
  - `codex` → `~/.codex/skills/` — путь Codex старого формата;
  - `all` → оба каталога (по умолчанию).

Статусы установки: `installed`, `unchanged`, `conflict`, `invalid`, `missing`. Отличающаяся
существующая копия получает статус `conflict` и сохраняется. Перезапись выполняется только с
явным `--replace`.

Пример для Codex:

```text
vanguard skills validate
vanguard skills install --client all
vanguard skills list
```

После установки перезапустите Codex, чтобы он увидел новые skills.

## Правила проверки

- `SKILL.md` должен начинаться с блока `--- ... ---` и быть в UTF-8.
- `name` — строчные буквы, цифры и дефисы; имя должно совпадать с именем папки.
- `description` обязателен. Поддерживаются строки в кавычках и блоки `|` / `>`.
- Размер `SKILL.md` — не больше 20 000 байт: `agents.skill_context` читает файл с этим
  ограничением (`read_bounded`).
- `vanguard doctor` проверяет skills проекта: поле `skills_validation` показывает число
  проверенных и невалидных skills, а невалидные skills добавляют предупреждение.

## Безопасность и происхождение

- Skills — это инструкции, а не разрешения. Они не отменяют approval gate, ограничения
  путей и проверки Vanguard.
- Внешние skills закреплены по commit; рядом лежат `PROVENANCE.md` и лицензия.
- Текст сторонних skills считается недоверенным вводом. Он не даёт права публиковать,
  писать людям, менять настройки других проектов или запускать произвольные команды.
- Самообучение не редактирует skills и доверенные правила автоматически. Предложение
  изменения проходит review человека.
- Секреты и ключи не хранятся в skills, планах и памяти.

## Security review

Use `vanguard skills audit` for a read-only review and `vanguard skills gate` for strict acceptance. See [Skill security](SKILL-SECURITY.md) and [Style skills](STYLE-SKILLS.md). Selected skills are checked before worker use.
