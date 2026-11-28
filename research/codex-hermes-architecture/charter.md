# Research charter

## Primary question

Как должна выглядеть проверяемая архитектура Vanguard для работы через Codex с Hermes как planner/worker, чтобы обычный запрос автоматически становился целью и durable-планом, а многочасовые/многодневные исследования и разработки продолжались через checkpoints, context rollover, evidence, memory, recovery и human gates? Какие лучшие практики подтверждены первичными/официальными источниками, какие противоречия есть, что безопасно интегрировать и как измерить эффективность?

## Scope and exclusions

- Scope: durable intake and goal formation from a Codex request; Vanguard MCP/controller and
  its task DAG; Hermes as planner/worker; context rollover and checkpoint/resume; evidence and
  provenance; project-scoped memory and review-only learning; recovery and unknown outcomes;
  human gates, rollback and least privilege; frozen benchmark and telemetry for effectiveness.
- Exclusions: changing Hermes or Codex internals; claiming ChatGPT Plus access for Hermes;
  automatic external publishing/messages; literal brain/neurotransmitter variables; hidden
  chain-of-thought capture; autonomous trusted-rule or model-weight edits; secrets or provider
  credentials in repository artifacts.

## Completion criteria

- Each substantive conclusion is linked to one or more source records and a specific locator.
- Contradictory or missing evidence and unresolved questions are made explicit.
- A reviewer can trace the synthesis back through claims to sources.
- The architecture has explicit trust boundaries, state transitions, failure/recovery paths,
  ownership of every durable artifact, and a reversible rollout plan.
- The benchmark compares the historical behavior, current cue-aware behavior, and any proposed
  goal/research improvements with declared metrics and no contaminated holdout.
- Hermes planner and worker routing is either live-tested with a configured provider or marked
  as a fixture-only result with the exact missing capability recorded.

## Subquestions

1. **Client and executor boundary:** what Codex provides (chat, permissions, MCP) versus what
   Vanguard owns (plan, goal, DAG, state, checks, evidence), and what Hermes owns (model/tool
   execution, its provider and local configuration)?
2. **Durable long-running work:** which patterns make a task survive context rollover, process
   exit, pause, retry and resume without replaying accepted side effects?
3. **Research quality:** how should source screening, claim/evidence links, contradiction logs,
   reproducibility metadata and human review be represented?
4. **Goal and planning intake:** what is the smallest explicit goal contract that turns a user
   request into success criteria, next action, bounded tasks and a stable handoff?
5. **Memory and control:** how should episodic evidence, reviewed lessons, uncertainty, stop/
   abstain, error monitoring and rollback interact without unbounded autonomy?
6. **Evaluation:** what benchmark scenarios and telemetry distinguish better orchestration from
   a faster model, and what thresholds justify promoting a pilot to core behavior?

## Research owner and start date

- Owner: user
- Started: 2026-11-28T11:52:05.173662+00:00
