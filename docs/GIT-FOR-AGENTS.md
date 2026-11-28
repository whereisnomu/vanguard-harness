# Git для агентской работы

Этот документ — источник истины для Git-операций worker и контроллера Vanguard. Он описывает
наблюдаемое поведение и границы полномочий; конкретный запуск хранится в `state.json`,
`events.jsonl` и `evidence/`.

## Базовая модель

Один агент выполняет одну ограниченную задачу в отдельном worktree и ветке. Агент владеет только
буквальными `paths` своей задачи. Контроллер владеет проверкой scope, коммитом, интеграцией,
восстановлением и доказательствами. Удалённая публикация и merge в защищённую ветку — отдельная
операция с отдельным разрешением.

Worktree разделяет рабочую копию, `HEAD` и индекс, но репозиторий и refs остаются общими. Это
изоляция workflow, не OS- или security-sandbox.

## Перед началом

Контроллер проверяет и сохраняет:

1. корень репозитория и путь текущего worktree;
2. имя ветки и `HEAD` OID;
3. `git status --porcelain=v2 -z --branch`;
4. базовый commit задачи и literal writable paths;
5. список worktree через `git worktree list --porcelain -z`.

Для скриптов используется porcelain, а не человекочитаемый вывод. `-z` обязателен при разборе
путей: имена могут содержать пробелы и специальные символы.

## Правила worker

- Читай `README.md`, затем только применимые документы из `docs/`.
- Работай только в выданном worktree и объявленных путях.
- Не коммить, не merge/rebase, не push и не меняй refs: эти действия принадлежат контроллеру.
- Перед handoff запусти ровно назначенные checks и `git diff --check`.
- Верни точные команды и наблюдённые коды/артефакты. Фраза «готово» не является evidence.
- Если scope, базовый HEAD, внешний результат команды или конфликт неясны — сохрани checkpoint и
  остановись с блокером.

## Правила контроллера

Перед и после каждой Git-мутации сохраняй Git snapshot в evidence. Минимальный snapshot содержит
`worktree`, `root`, `branch`, `head` и полный machine-readable `status`.

Проверяй diff слоями:

```text
git diff --name-status --no-renames <base>...HEAD
git diff --cached --name-status
git diff --check
```

Первый diff показывает результат задачи относительно базы, второй — то, что попадёт в commit.
Путь считается допустимым только если он входит в literal ownership set. После checks controller
повторяет scope и проверяет, что checks не изменили staged merge content.

При merge или rebase сохраняй `MERGE_HEAD`/текущую фазу и исходный OID. Conflict — это resumable
state: допустимы только явные `continue`, `abort` или human-directed resolution. Автоматическое
«решение» конфликтов за счёт чужих изменений запрещено.

## Recovery и опасные команды

`reflog` и `ORIG_HEAD` помогают найти прежний ref, но являются локальным и ограниченным по времени
механизмом. Они не заменяют durable checkpoint с OID и evidence.

`reset --hard`, `clean -d`, `clean -x`, `clean -X`, `worktree remove --force`, `branch -D` и
force-push требуют отдельного target-specific разрешения. Перед разрешённой destructive-операцией:

1. запиши snapshot и точный target;
2. выполни dry-run, если команда его поддерживает;
3. проверь allowlist путей/refs;
4. выполни операцию только в выделенной рабочей копии;
5. запиши post-snapshot и результат.

Основную пользовательскую рабочую копию Vanguard не reset/stash/clean/commit-ит.

## Remote и GitHub

Локальные тесты не доказывают GitHub mergeability, reviewer identity, CODEOWNERS на base branch,
trusted source status check или Verified signature. Для удалённого репозитория рекомендуются:

- protected default branch и PR before merge;
- required reviews, CODEOWNERS approval и required checks на latest SHA;
- запрет force-push и удаления защищённой ветки;
- агентские credentials не выше Write и без bypass/Admin по умолчанию;
- подписанные commits только при наличии управляемого signing identity.

Настройка branch protection/rulesets, CODEOWNERS-владельцев, signing и merge queue зависит от
конкретного GitHub account/plan и не включается автоматически этим harness.

## Completion checklist

Перед интеграцией должны быть наблюдаемы:

- точный base и task commit;
- diff только в declared paths;
- `git diff --check` без новых ошибок;
- checks с реальными кодами и сохранёнными логами;
- clean worker/integration worktree после проверки;
- post-merge snapshot и повторные integration checks;
- отдельное решение для commit/push/PR/deploy.

## Источники

- [Git worktree](https://git-scm.com/docs/git-worktree), [status](https://git-scm.com/docs/git-status),
  [diff](https://git-scm.com/docs/git-diff), [merge](https://git-scm.com/docs/git-merge),
  [reflog](https://git-scm.com/docs/git-reflog), [reset](https://git-scm.com/docs/git-reset),
  [clean](https://git-scm.com/docs/git-clean).
- GitHub Docs: [protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches),
  [ruleset rules](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets),
  [CODEOWNERS](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners).
- [OpenAI Harness engineering](https://openai.com/index/harness-engineering/),
  [Anthropic long-running agents](https://www.anthropic.com/research/effective-harnesses-for-long-running-agents),
  [OpenAI workflow evidence](https://developers.openai.com/cookbook/examples/codex/iterating-development-workflows-with-codex),
  [OpenAI guardrails and human review](https://developers.openai.com/api/docs/guides/agents/guardrails-approvals).

Полный source-grounded разбор и unresolved policy questions: `research/git-agent-practices/`.
