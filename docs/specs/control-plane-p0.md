# Control plane P0: run envelope and operation evidence

Статус: реализовано в P0 и усилено локальным P1 enforcement-срезом, 29.11.2026.

## Решение

Vanguard получает минимальный control-plane поверх существующего controller/worker lifecycle:

- `src/vanguard/control_plane.py` задаёт версионированные JSON-контракты `run_envelope`,
  `policy_decision` и `operation`, а P1 дополняет их task envelope;
- `runner.py` создаёт `run-envelope.json` при старте запуска и проверяет его при `resume`;
- `control-plane.jsonl` — локальный append-only журнал; он хранит metadata, correlation IDs,
  evidence references, usage class и digest, но не prompt, response или секрет;
- повторная запись с тем же `operation_id` и тем же idempotency key возвращает `replay`, а
  несовместимая запись обнаруживается как ошибка; неизвестный outcome и неизвестная стоимость
  остаются явными состояниями.

P0 остаётся evidence seam, а P1 authorizes только охваченные локальные model/tool seams через
отдельный append-only `dispatch.jsonl`. Это не OS sandbox и не готовый внешний policy gateway:
Codex/Hermes subprocess internals, planner calls и controller checks остаются opaque.

## Почему это выбрано

Исследование `research/ai-engineering-stack-2026-2027/synthesis.md` и связанная работа
`research/ai-researchers-agent-monitoring-2026/` сходятся на том, что следующая полезная
граница — run contract → action → evidence → check, а не второй orchestrator. Текущий
Vanguard уже имеет goal/spec/DAG, worktrees, checkpoints, integration gates и human-gated
learning, но не имел единого run-wide контракта для risk/data/model/policy/rollback metadata.

Решение согласуется с [OWASP Prompt Injection](https://genai.owasp.org/llm2026/llm012026-prompt-injection/)
и [OWASP Tool Misuse](https://genai.owasp.org/agentic-applications-2026/asi02-tool-misuse-and-exploitation/):
prompt и tool output не являются ACL. Поля остаются совместимыми с направлением
[OpenTelemetry GenAI conventions](https://opentelemetry.io/docs/specs/semconv/registry/attributes/gen-ai/),
но P0 не подключает внешний exporter и по умолчанию не записывает content.

## Контракт и инварианты

`run_envelope` фиксирует `run_id`, run-level `task_id`, goal/spec reference, risk и data class,
allowed tools/paths, provider/model/version, policy version, time/retry/cost budgets и rollback
target. `cost_status=unknown` запрещает числовую стоимость.

`policy_decision` фиксирует decision (`allow|deny|approval_required`), tool/resource/action,
reason, policy version и correlation IDs. `operation` фиксирует idempotency key, typed status
(`completed|failed|unknown|negative|paused`), decision reference, evidence references, latency,
normalized usage и optional SHA-256 digest редактированного payload. Raw payload не является
полем схемы; secret/content-похожие поля отклоняются fail-closed.

Журнал требует envelope до decision, decision до operation и не позволяет `completed` после
`deny` или `approval_required`. Это не exact-once гарантия внешнего эффекта: при timeout нужен
будущий read-back/reconciliation слой.

## Enforcement point, benefit и failure mode

| Граница | Польза | Возможный отказ | Откат |
|---|---|---|---|
| `runner.initialize` / `resume` | каждый новый run имеет проверяемый metadata envelope | старый или вручную испорченный envelope останавливает resume | осмотреть run; вернуть commit P0; старые runs остаются читаемыми |
| `ControlPlaneLog.append_*` | порядок envelope → decision → operation, replay и unknown state | повреждённый JSONL или конфликт idempotency останавливает запись fail-closed | сохранить файл для forensic review; не переписывать и не «чинить» историю на месте |
| `validate_*` | bounded JSON, safe paths, no secret-looking fields | слишком строгая схема блокирует неизвестный provider field | добавить versioned adapter после теста, не расширять контракт молча |

## Acceptance metrics for P0

- 100% новых runner runs имеют валидные `run-envelope.json` и одну запись envelope в журнале.
- 0 raw prompt/response/secret fields в принятых records; digest — единственный payload-derived
  artifact.
- 100% операций имеют correlation IDs и policy decision reference до записи operation.
- `unknown` не преобразуется в `completed`, а unknown cost не преобразуется в `0`.
- одинаковый idempotent append детерминированно даёт `replay`; conflicting duplicate даёт ошибку.
- существующие plan v1, CLI, MCP, Git/worktree и research boundaries остаются совместимыми.

## Отложено

P2: реальный PEP/политика для внешних subprocess/tools, short-lived mock identity,
deny-by-default egress и 20–30 adversarial system eval cases. Это требует отдельной спецификации
и выбора OS boundary на Windows.

P2: redacted OTel adapter, append-only cost ledger с versioned price snapshots, security scan
gates, release packet и restore drills. Learned router, swarm, vector DB, второй orchestrator и
автоматическая promotion trusted policies не входят в дорожную карту без собственных eval/labels
и human review.

## Проверки

Поведением покрыты `tests/test_control_plane.py` и публичный runner сценарий в
`tests/test_runner.py`. Полная приёмка остаётся обязательной командами из `AGENTS.md`: pytest,
ruff, demo и просмотр diff.
