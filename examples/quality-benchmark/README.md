# Контрольные задачи качества

Пять независимых задач на стандартной библиотеке Python. Тесты входят в исходный
commit и находятся вне writable paths задач. Это небольшой синтетический набор,
пригодный для проверки процедуры сравнения.

Создайте отдельный проект в новом каталоге:

```powershell
.venv/Scripts/python.exe examples/quality-benchmark/init.py .vanguard/quality-seed
```

Для каждого выбранного профиля выполните один и тот же план на этом проекте,
указывая новый каталог запуска. Сначала можно посмотреть команды с `--dry-run`.
Живой запуск обращается к выбранному backend и может расходовать его лимит.

```powershell
.venv/Scripts/python.exe -m vanguard run examples/quality-benchmark/plan.json --repo .vanguard/quality-seed --profile codex_luna_max --run-dir .vanguard/runs/quality-codex
.venv/Scripts/python.exe -m vanguard run examples/quality-benchmark/plan.json --repo .vanguard/quality-seed --profile hermes --run-dir .vanguard/runs/quality-hermes
.venv/Scripts/python.exe -m vanguard compare-runs .vanguard/runs/quality-codex .vanguard/runs/quality-hermes
```

Профиль Hermes использует настроенный удалённый провайдер и отдельную авторизацию.
Повторите каждый профиль в новом
каталоге, сохраняя исходный commit, план и проверки. Сравнение сообщает первую
приёмку, наблюдённые ремонты и доступные usage. Проверьте также diff и независимые
критерии качества. Совпадение плана и базы само по себе не подтверждает одинаковые
версии моделей и окружения. Отсутствующие свидетельства остаются неизвестными.
