# Proposal: durable goal contract and Hermes-first routing

Status: implementation candidate; human review required before promotion beyond this repository.

## Problem

The controller can persist a plan and task DAG, but a new context sees only the spec excerpt and
task. It has no first-class objective/criteria/next-action artifact. Hermes is installed as a
worker profile, yet the planner route previously selected the local API client for any non-Codex
backend.

## Proposed change

1. Add a bounded `goal` object to plan version 1 with `objective`, `success_criteria`, `status`,
   `next_action` and `source`.
2. Derive a safe fallback from the user request and validated spec when a planner omits goal.
3. Persist the goal in lifecycle/run state, write `GOAL.md`, and include only the goal excerpt in
   worker/session context.
4. Route Hermes planning through `hermes chat --query-file - --oneshot` with no toolsets,
   isolated `HERMES_HOME`, `--run-budget`, safe mode and explicit provider configuration.
5. Keep checks, scope, merge, resume, human approval and memory promotion under controller
   ownership.

## RED/GREEN acceptance

- A planner output without goal receives a deterministic fallback goal.
- An invalid goal fails contract validation before a process/worktree starts.
- `GOAL.md` and `SPEC.md` are created from the persisted plan.
- worker context contains the objective and next action but no hidden transcript.
- fake Hermes planner captures the correct CLI, isolated environment and no toolset.
- current full suite, Ruff, demo and research validation pass.

## Rollback

Revert the goal normalization/context commit. Existing plans without `goal` remain accepted by
the compatibility validator; no remote permissions, model weights or trusted memory are changed.
