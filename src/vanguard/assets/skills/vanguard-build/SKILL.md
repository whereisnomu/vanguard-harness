---
name: vanguard-build
description: Build a repository change with the Vanguard harness using a specification, small dependent tasks, isolated Git workers, and verified integration. Use for multi-step software work in a Vanguard checkout or when the user explicitly requests this harness.
---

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
