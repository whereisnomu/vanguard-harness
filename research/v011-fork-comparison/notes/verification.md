# Проверка

Дата 2026-12-16. Команды выполнялись в локальном форке, используя его .venv.
Исходники и Git refs форка не изменялись.

- `python -m pytest -q -p no:cacheprovider tests/test_context_view.py tests/test_dynamic_agents.py tests/test_swarm_helpers.py tests/test_token_budget.py tests/test_research_cli.py tests/test_hardening_completion.py tests/test_paths_and_hardening.py tests/test_release_closure.py` — 72 passed in 15.52s.
- `python -m ruff check --no-cache src tests tools` — All checks passed.
- `python tools/verify_release.py` — ok=true, version=0.12.0, wheel=null.
- Полный pytest остановлен после нескольких минут примерно на 32% для ограничения времени сравнения. Полного результата нет.
- Вызовы настоящей модели, производительность, wheel install и удалённый CI не проверялись.

Методика подсчёта использует локальные `git diff --shortstat` и
`git ls-files --others --exclude-standard`. Значение net роста Python-файлов получено
подсчётом строк файлов тега и текущего дерева. Описание команд есть в
[документации Git diff](https://git-scm.com/docs/git-diff) и
[Git ls-files](https://git-scm.com/docs/git-ls-files).
