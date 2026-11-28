# Архитектурная ревизия Codex → Vanguard → Hermes

Дата среза: 2026-11-28. Это ревизия контролируемого harness, а не обещание автономной
работы без провайдера, разрешений или человеческих решений.

## Итоговый вывод

Архитектура в целом корректна: Codex должен быть интерфейсом и approval surface, Vanguard —
детерминированным controller, Hermes — заменяемым planner/worker, а Git/evidence/checkpoints —
источником состояния. Но обнаружены два пробела:

1. Hermes был подключён только как worker. `planner_for` отправлял профиль Hermes в локальный
   OpenAI-compatible `ChatClient`, из-за чего попытка подготовки плана уходила на
   `127.0.0.1:1234` вместо Hermes CLI.
2. План имел `name/spec/tasks`, но не имел явного durable `goal`, который переживает контекстные
   окна и связывает запрос, критерии успеха и следующую задачу.

Оба пробела исправлены в текущем срезе и покрыты RED/GREEN тестами: Hermes planner теперь идёт
через Hermes CLI, provider передаётся явно, а goal contract материализуется и сохраняется в
plan/lifecycle/`GOAL.md`/worker context. Goal не заменяет checks, scope или approval gates.

## Архитектура после ревизии

```text
Codex Desktop / CLI
  conversation, user intent, approvals, status
              │ local stdio MCP
              ▼
Vanguard intake/controller
  request → goal → spec → DAG → risk review → persisted plan
  owns: Git, paths, dependencies, checks, state, merge, resume, evidence
              │ selected profile: hermes
              ▼
Hermes adapter
  planner: safe tool-less JSON plan request
  worker: bounded task in declared worktree, query-file, run budget
  provider: explicit Hermes config/OAuth/API/local endpoint
              │
              ▼
Worker attempt
  task context + goal excerpt + checkpoint/session state
  tool action → observed result → acceptance checks
              │
       ┌──────┴─────────┐
       ▼                ▼
  evidence/event log   recovery/unknown outcome
       │                │
       └──────┬─────────┘
              ▼
  controller verification → commit/merge or pause/review
              │
              ▼
  project memory / research workspace
  only evidence-backed facts and reviewable proposals
```

Trust boundaries:

- Codex/Hermes text is untrusted model output until the JSON plan contract validates it.
- Hermes provider/auth is separate from Codex Desktop; installed CLI does not imply a working
  model route.
- Worker checks are evidence, not final acceptance; the controller reruns them after integration.
- A checkpoint is durable state, not a hidden chain-of-thought transcript.
- Research claims require source locators and remain project-local until human review.

## Evidence and contradictions

| Question | Evidence | Decision |
|---|---|---|
| Does context compaction alone solve long work? | No; long-running agent work benefits from initializer, small increments, progress files and clean state [C-001]. | Keep checkpoints, task DAG and clean handoffs. |
| Should Codex and Hermes be nested orchestrators? | No evidence requires two schedulers; Hermes can be an adapter behind one controller [C-005]. | Vanguard owns lifecycle; Hermes executes. |
| Can Hermes work inside Codex automatically? | Yes as a configured profile, but provider/auth is independent [C-003, C-004]. | Add explicit diagnostics and provider fields; never infer readiness from installation. |
| Should the harness save full reasoning? | No. Provenance standards support entities/activities/agents and reproducibility, not private thought logs [C-006]. | Save concise decisions, observations, tool intent/result, evidence and checkpoints. |
| Should every research output become shared memory? | No; FAIR/PROV/NIST support traceable reuse, testing and oversight, not automatic promotion [C-006, C-008]. | Keep candidates project-scoped and human-reviewed. |
| Should model/provider and orchestration be evaluated together? | That confounds the result; provider availability and model capability are separate variables [C-011]. | Use fixture, routing, and live-provider benchmark layers. |

## Goal contract

The durable plan should carry:

```json
{
  "goal": {
    "objective": "one bounded outcome from the user request",
    "success_criteria": ["observable acceptance condition"],
    "status": "active",
    "next_action": "first task id",
    "source": "user-request|planner|human-review"
  }
}
```

The controller creates a fallback goal when a planner omits it, but validates any model-provided
goal. Goal status changes only from durable controller events (`active`, `paused`, `completed`,
`failed`); a worker cannot declare global success. `SPEC.md`, `GOAL.md`, worker context and
checkpoint handoff expose the same goal, so a fresh Hermes context knows what to advance.
Run state now also stores `goal.revision/history`; controller transitions update `GOAL.md` and the
lifecycle manifest on task progress, resume, pause, failure, interruption and final completion.
Remaining gaps are stage-specific durable approval records/capability policy, reconciliation for
ambiguous external side effects, and a supervisor/lease for host restart.

## Frozen benchmark

Use three layers and never mix their conclusions:

1. **Controller fixture:** fake planner/worker; tests plan validation, goal persistence, path
   scope, pause/resume, unknown side effect and merge gates. No model claim.
2. **Routing fixture:** fake Hermes executable captures argv/env; verifies planner and worker use
   Hermes, `query-file`, bounded `run-budget`, isolated `HERMES_HOME`, and selected provider.
3. **Live provider suite:** same frozen tasks with a named Hermes provider/model, recorded version,
   prompt hash, task fixture hash, run budget and usage. Compare current behavior, goal contract,
   and later pilots. A local LM Studio failure is a provider-availability result, not a harness
   quality result.

Minimum scenarios: normal one-task change, two-window continuation, interrupted worker, unknown
`run_check`, repeated failure, conflicting project memories, stale research source, and a human
approval boundary. Primary metrics: accepted result, severe/scope errors, premature completion,
recovery success/time, duplicate side effects, evidence completeness, goal persistence after
rollover, context bytes, model/tool calls, latency and cost.

Независимый аудит benchmark-а сохранён в `notes/evaluation-and-research-quality.md`. Он добавляет
обязательное разделение `provider-unavailable`/`timeout`/`invalid`/`semantic-failure`, frozen task
manifest, минимум 3 повтора для fixture и 10 валидных реплик для live pilot, а также stop-the-line
при secret exposure, scope violation, duplicate side effect или bypass human gate. Это критерии
операционного пилота, не результаты проведённого live сравнения.

## Rollout decisions

- **Deploy:** Hermes planner routing fix; explicit provider selection; durable goal field, revision
  history and artifacts after RED/GREEN.
- **Pilot:** selective replay, typed uncertainty/abstain modes, versioned semantic lessons and
  adaptive working-set budgets.
- **Reject:** literal neurotransmitter knobs, raw chain-of-thought replay, model-weight edits,
  autonomous external publishing, and a second recursive scheduler.

## Research limitations

Official vendor guidance is engineering evidence, not independent proof of universal quality.
Hermes docs establish CLI/provider behavior but not that a particular account is authenticated.
Anthropic long-running guidance supports incremental artifacts and clean state but does not prove
Vanguard-specific gains. The benchmark must therefore report fixture-only, routing-only and live
provider-backed results separately.

The durable architecture is therefore fail-stop and manually resumable, not an autonomous
multi-day service: a detached process may outlive the Codex window, but process/host loss still
requires an explicit resume. This boundary is intentional until a supervisor, lease and recovery
policy are separately designed and tested.

Live smoke observation after OAuth: Hermes reported the `openai-codex` credential as logged in, but
the gateway rejected `--run-budget` and required an explicit model. The adapter now omits that
provider-incompatible flag and relies on Vanguard's outer process timeout; bounded 60-second probes
for both `gpt-6.2-sol` and the documented `gpt-6-sol` fallback ended with timeout code 124 and no
answer. Therefore provider authentication is verified, provider-backed semantic quality is not,
and the live arm remains unavailable for quality claims.
