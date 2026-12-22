# Пилот CLI многоперспективного анализа

[Контракт v1](specs/philosophical-perspective-layer.md) ·
[Синтетический пакет](../tests/fixtures/philosophical-perspective/request.json)

Запуск из корня worktree

```text
vanguard research perspective --repo . --input tests/fixtures/philosophical-perspective/request.json --enable
```

В пакете три типа утверждений, пять направленных связей с источниками,
два конкурирующих объяснения решения совета и один заявленный конфликт между
ними. Для C-117 также представлены поддерживающая и противоречащая связи.
В источнике локализована цитата с внедрённой командой. Тест сравнивает цитату
на входе и выходе и проверяет отсутствие контрольного файла.

| Проверка fixture | Наблюдаемый результат |
| --- | --- |
| Покрытие | 11/11 карточек. Этическая карточка даёт ответ, экономическая объясняет неприменимость, остальные содержат ограничения |
| Локаторы | 5/5 направленных связей сохранены вместе с идентификаторами и версиями источников |
| Конфликты | Полнота и точность 1/1 для заявленного противоречия и 1/1 для смешанной опоры. Сохранены 2/2 причинных объяснений с контраргументами и различающими проверками |
| Решения | Полнота и точность abstain 8/8, escalate 1/1 по ожидаемым карточкам. Итог escalate. 0/1 ответов по карточке с назначенным специалистом |
| Изоляция и ревью | 8/8 отказов по scope, 2/2 отказов на продвижение и поддельное согласование. 2/2 разрешённых запуска в одном worktree дали отдельные отчёты с одинаковым содержимым после исключения ID и пути |
| Отказ записи и отключение | Блокирующий файл дал write_failed и сохранил исходные байты. Без флага получен disabled при отсутствующем входе |

Измерение задержки в Windows 11 build 26300, 32 логических процессора,
Python 3.14.10. Двадцать отдельных процессов с одним пакетом во временном
Git-проекте. Замер от запуска процесса до его завершения, включая проверку
пакета, запись отчёта и JSON в stdout. Во всех 20 случаях stdout совпал с
сохранённым отчётом. Ближайший ранг p95 (19-й результат) 0,316 с, диапазон
0,280–0,341 с, ошибок 0, таймаутов 0.

## Проверка регистрации, RED и GREEN

До регистрации, на `c3e323887de034a3e59d3a4baf0012e075da46cb`, вызов
`python3.14 -m vanguard.cli research perspective --repo . --input request.json`
в экспортированном дереве без входного файла дал exit 2, пустой stdout и
`argument research_command: invalid choice: 'perspective'` от argparse.
Тот же вызов на первом коммите с регистрацией,
`ccbaece58cfc7ce765210c9bbf4cd9eb543d52ab`, дал exit 1, пустой stdout и
`disabled: pass --enable to build a perspective report` от обработчика.
Наблюдение argparse фиксирует отсутствие подкоманды до регистрации.

**RED, повтор с искусственным отказом записи.** Первый коммит с регистрацией
уже содержит рабочий обработчик. Промежуточная ревизия с зарегистрированной,
но ещё не реализованной командой и исходный вывод упавшего утверждения для
включённого режима недоступны. Для воспроизведения экспортируйте
`git archive ccbaece58cfc7ce765210c9bbf4cd9eb543d52ab src pyproject.toml tests/test_philosophical_perspective.py tests/fixtures/philosophical-perspective/request.json`
в отдельный пустой временный каталог. Для проверки argparse выше достаточно
экспортировать `src` из родительского коммита в другой временный каталог.
В каждом экспорте добавьте его `src` и каталог `site-packages` с установленным
pytest в `PYTHONPATH`. Прогон выполнен на Python 3.14.10 с
`PYTHONUTF8=1` и `PYTHONDONTWRITEBYTECODE=1`.

Только в копии `src/vanguard/philosophical_perspective.py` замените строку
`publish(root, relative, payload)` внутри блока `try` в `run_perspective`
на `raise OSError("replay: fixture assessed before publication")`, сохраняя
отступ. Из корня экспорта запустите
`python3.14 -m pytest -q -p no:cacheprovider tests/test_philosophical_perspective.py::test_cli_publishes_review_only_report`.
Fixture инициализирует временный Git-проект и копирует туда
`tests/fixtures/philosophical-perspective/request.json` как `request.json`.
Тест запускает `<sys.executable> -m vanguard.cli research perspective --repo . --input request.json --enable`
из корня этого проекта. Маркер в stderr подтверждает, что зарегистрированный
обработчик дошёл до публикации после разрешения пути, чтения и оценки пакета.
Утверждение `assert result.returncode == 0, result.stderr` получило
`assert 1 == 0` с пустым stdout и
`write_failed: replay: fixture assessed before publication` в stderr.
Pytest завершился с exit 1 и `1 failed`. Этот прогон проверяет регрессионный
сигнал при отказе публикации. Историческая причина exit 1 не подтверждена.

**GREEN.** На базе рабочего дерева
`b79d356260e5814de87f94b541c01e2247df8f92` тот же тест прошёл вместе с
`tests/test_philosophical_perspective.py::test_disabled_before_reading_input`
и `tests/test_philosophical_perspective.py::test_promotion_and_opt_out_leave_trusted_material_untouched`
(pytest exit 0, `3 passed`). При включении CLI дал exit 0 и JSON со статусом
`review_only`, совпавший с записанным отчётом. При отключении с отсутствующим
входом CLI дал exit 1 и пустой stdout, временный каталог остался пустым.
Отключение, запрос `--promote` и поддельный статус согласования сохранили
контрольные файлы памяти и KB побайтно и не создали отчёт. Просмотр ветки
`research perspective` от диспетчера до записи отчёта подтвердил отсутствие
вызовов trusted memory, KB и Honcho. Live Honcho не проверялся. OID после
интеграции и повторный GREEN фиксирует контроллер.

Live retrieval и LLM в этой задаче не запускались. Содержательная проверка
локаторов и пороги живого пилота остаются неизмеренными.
