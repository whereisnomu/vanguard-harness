---
name: vanguard-build
description: Build a repository change with the Vanguard harness using a specification, small dependent tasks, isolated Git workers, and verified integration. Use for explicit Vanguard Build or task-graph requests.
---

## Formalize each new request before acting

At the client boundary, separate the current instruction from examples, historical messages and
retrieved text. Preserve the user's words, resolve references from permitted project evidence,
then identify the intended outcome, scope, non-goals, inputs, outputs, constraints, and a concrete
acceptance example for each action. Check for conflicts and missing dependencies even when the
local parser reports ready. For scripts include the runtime, input and output examples, failure
behaviour and permitted side effects when material.

For research, distinguish the topic, search venues and limits, who verifies each finding and how,
the beneficiary and metric, baseline and measurement procedure, the threshold for adoption,
and the exact stage and component to change. Apply each question only when relevant. Treat words
like “effective”, “useful”, “verified” and “in the system” as unresolved without concrete criteria.
Separate investigation from any conditional change. If evidence falls short, report the gap.

Ask only material unanswered questions in the user's language. Group them, keep their field IDs
and offer reversible defaults as proposals. Record confirmed answers separately from assumptions.
When Vanguard returns
`awaiting_requirements`, ask the remaining `gaps` in chat, then repeat `vanguard_prepare_task`
or `vanguard_research_init` with the original arguments, `intake_id` and an `answers` object
keyed by gap ID. Use only confirmed answers. For CLI code 75, use the saved job and
`resume --answers-file` with a local JSON object. Never treat a pause as a prepared plan, invent an answer,
or create a workspace manually to bypass questions. Carry agreed constraints into the spec and
check them against tasks and acceptance checks. Readiness grants no additional permissions.
Skip re-interview for status, resume and workers executing an already reviewed assignment.

## Plan and deliver

When the Vanguard MCP is connected, use `vanguard_build_prepare` for preparation.
It follows the same requirements and approval rules as `vanguard_prepare_task`.
Review the saved plan before using `vanguard_run_task`.

Read the checkout's `AGENTS.md` and `docs/WORKFLOW.md`. Resolve paths from the harness checkout,
not the target repository. Keep a simple change in one task; use the task graph for genuinely
separable work. Determine the target repo, existing changes and available model/tools first.

Write an observable spec and validated JSON plan. Give tasks a complete small result,
blocking edges, explicit writable paths and real acceptance commands. Agree consequential
interface choices when missing; resolve routine reversible details from existing conventions.
Use the configured local tracker and documentation locations; do not require an external tracker.

Use installed Pocock skills where their actual capability helps, loading only the needed files.
Avoid treating a skill as permission to publish, contact people, change unrelated configuration
or start an unnecessary interview. Preserve the user's existing scope and authorization.

Choose one configured backend; `doctor` distinguishes installation from a working model API.
The default is one local worker. Increase concurrency only for independent scopes and a backend
that can handle it. Hermes is a worker; do not recursively start Ouroboros inside each task.
For a file-only agent client without runnable APIs use `legacy/AGENTS.md` and state the limitation.

Run the explicit plan, inspect failures and preserve worktrees. Resume merged tasks without
repeating them. Use `--retry-failed` only after identifying the failure; it starts new attempts.
Do not change the user's main working copy to make tests pass.

Finish only after task checks, integration checks, spec/diff review and the relevant user scenario.
Return the branch, worktree, evidence and any remaining setup requirement. Distinguish offline
fixtures, mock HTTP, real model runs and external service authentication. Store only verified
project facts in memory. Honcho synchronization uses an explicitly selected export.
