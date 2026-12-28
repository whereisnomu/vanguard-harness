# Проверки

Локальная копия исходников проверялась с PYTHONPATH, указывающим на её `src`.
Использован существующий Python из виртуального окружения проекта. Модели и
внешние исполнители не запускались.

| Проверка | Результат |
| --- | --- |
| `pytest -q tests/test_coordination.py` | 12 passed |
| `pytest -q tests/test_control_plane_policy_evidence.py tests/test_control_plane_adversarial.py tests/test_control_plane_reconciliation.py tests/test_session_bundle.py` | 45 passed |
| `ruff check src/vanguard/coordination.py tests/test_coordination.py` | All checks passed |
| `git diff --check -- src/vanguard/coordination.py tests/test_coordination.py` | успешно |
| `vanguard.contracts.load('examples/agent-evidence-recovery/plan.json')` | план валиден |

Тесты координации используют временные Git-репозитории, включая вложенный
нерепозиторный каталог, чужой реестр и конфликт путей с доступной альтернативой.
Проверки control plane и сессий используют локальные тестовые сценарии.
Проверка работающей модели и системной изоляции в эти результаты не входит.

Просмотр проекта через Vanguard завершился CoordinationError. Общий реестр
сохранён без изменений. Достоверно подтвердить отсутствие других владельцев
путей через этот реестр не удалось. Контроллер исполнения не запускался.
