# Research charter

## Primary question

Как корректно встроить официальный Claude Code в Vanguard Harness как дополнительный backend для planner и worker, сохранив текущие границы Vanguard по задачам, Git и приёмке?

## Durable goal

- Objective: исследовать официальный интерфейс Anthropic и реализовать opt-in профиль Claude Code в Vanguard.
- Success criteria:
  - сравнить официальный CLI и Agent SDK по первичным источникам;
  - установить поддерживаемый способ запуска, формат ответа, авторизацию и ограничения permission/config;
  - проверить seams профилей, planner, worker, controller и acceptance;
  - добавить профиль Claude, маршрутизацию, диагностику, usage evidence и offline mock tests;
  - не помещать credential values в конфигурацию, планы или логи;
  - отметить ограничения live-проверки и пройти provenance validation.
- Status: active.
- Source: user-request.
- Next action: проверить provenance и подготовить Vanguard implementation plan.

## Scope and exclusions

- Scope: официальный Anthropic Claude Code CLI (claude -p) как сравниваемый headless interface; Claude Agent SDK как предпочтительный Python integration interface; JSON/API output, auth, billing/product rules, permissions, settings, hooks, MCP, sessions, profiles, planner, worker, diagnostics, usage evidence and docs.
- Exclusions: установка SDK/Claude Code, вход в аккаунт или live model call, передача кода в Anthropic, проксирование/перехват Claude.ai subscription OAuth credentials, cloud sessions, desktop/UI automation, provider catalog, performance benchmark, broad security audit.
- Baseline: checkout HEAD 79b339c02728900522a148016dbed41fc5254447; original working tree имел 20 незакоммиченных записей до добавления research workspace. Implementation выполняется в чистом отдельном worktree.

## Subquestions

1. What are the official programmatic CLI and Agent SDK interfaces, structured output and exit semantics?
2. Which authentication routes are documented for product integrations, and which usage/billing/account constraints apply?
3. How do headless permission modes, settings, hooks, MCP and tool allowlists behave for an unattended worker?
4. Which Vanguard profile, planner, worker, CLI and evidence seams need changes, and what cannot be enforced by a Git worktree?
5. What is the smallest useful implementation verifiable without a live Claude account?

## Completion criteria

- Substantive research conclusions link to official Anthropic pages or pinned Vanguard file locators with specific sections/lines.
- Recommendation distinguishes documented behavior from inference and states authentication, billing, install, and sandbox limits.
- Implementation is opt-in, locally configured, does not install/authenticate Claude Code, and does not store credential values.
- Tests cover missing package/key, planner/worker routing, result/error handling, profile behavior, and relevant permissions; external model behavior remains explicitly unverified.
- Vanguard provenance validation succeeds. No shared-KB promotion without human review.

## Research owner and start date

- Owner: user
- Started: 2026-12-03
