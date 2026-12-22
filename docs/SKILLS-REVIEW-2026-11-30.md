# Skills review gate — 2026-11-30

Статус: **локальный gate реализован; внешняя установка NVIDIA отложена**.

## Локальный каталог

- Проверено 38 каталогов `.agents/skills/`.
- Frontmatter и соответствие `name` имени каталога проходят структурную проверку.
- Обычный аудит не обнаружил critical findings.
- Строгий gate останавливается на `wizard`: два high-сигнала `credential-access` связаны с
  обработкой секретов. Это не доказательство вредоносности, но автоматическая установка без review
  здесь запрещена.
- Информационные URL в provenance/license/reference-файлах не блокируют сами по себе.
- `clear-prose` проходит gate и интегрирован автоматически в worker-facing ответы.

Команды:

```powershell
.venv/Scripts/vanguard.exe skills audit --root .agents/skills
.venv/Scripts/vanguard.exe skills gate --root .agents/skills --skill clear-prose
```

`skills gate` всегда строгий: любой `review` или `blocked` возвращает ненулевой код. Сканер читает
bundle как данные, не запускает его и не является OS sandbox.

## NVIDIA SkillSpector

Проверенный источник: [NVIDIA/skillspector](https://github.com/NVIDIA/skillspector), commit
`aadffa3c4284877924df1b63e559ec3e8318281c`, package version `2.13.7`, Apache-2.0. На этом commit
в source tree 615 файлов; проект experimental и имеет широкий dependency graph: AST/tree-sitter,
YARA, provider SDKs и optional MCP/LLM integrations.

Проверенные ограничения:

1. LLM-анализ включён по умолчанию; upstream README прямо указывает, что analyzer-eligible file
   contents отправляются выбранному provider. Для локального режима нужен `--no-llm`.
2. SC4 по умолчанию обращается к OSV.dev с dependency coordinates. Для полностью локального режима
 нужен локальный OSV snapshot или отдельная сетевая политика.
3. Репозиторий сам предупреждает, что не гарантирует network isolation для всех CI jobs.
4. Installation pulls substantial third-party software; license and update review остаются на стороне
   владельца Harness.

Решение: **не устанавливать автоматически в текущем gate**. Источник легитимный и лицензия ясна, но
условие «всё нормально» не выполнено: слишком широкая поверхность, внешняя сеть и default LLM path.
Локальный zero-dependency scanner остаётся preload-контролем; SkillSpector можно добавить позже как
явно opt-in второй static gate в изолированном окружении.

Безопасный план повторной проверки:

```text
project-local Python 3.12 venv
→ pinned SkillSpector commit
→ skillspector scan --no-llm --fail-on-incomplete
→ local `vanguard skills gate`
→ local OSV snapshot или явно разрешённый network route
→ no MCP/HTTP server by default
```

## Humanization skills

Проверены как кандидаты, но не установлены: [humanize-skill](https://github.com/ameenmo/humanize-skill),
[humanize](https://github.com/ccf/humanize), [humanizer](https://github.com/hannsxpeter/humanizer),
[unslop](https://github.com/westonhancock/unslop) и [better-writing](https://github.com/forjd/better-writing).
Их instructions — такой же untrusted input, как и любой другой skill. Для текущего Harness достаточно
локального `clear-prose`: он меняет только ясность, ритм и тон, не пытается обходить детекторы и не
может менять безопасность, полномочия или acceptance criteria.

## Git gate

Commit, merge, push и PR не выполнялись. Существующие изменения рабочей копии сохранены. Поскольку
рабочая копия уже была dirty, новая durable Vanguard task не создавалась; цель и результаты этого
review сохранены в этом документе.

## Verification

- `pytest -q`: **291 passed, 3 skipped**.
- `ruff check src tests tools`: **All checks passed**.
- `git diff --check`: без ошибок.
- `skills gate --root .agents/skills --skill clear-prose --format json`: **pass**, exit 0.
- Полный `skills gate --root .agents/skills --format json`: **blocked**, ненулевой exit из-за
  `wizard`; это ожидаемый результат строгого gate.
