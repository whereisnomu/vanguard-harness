# Research charter

## Primary question

Какие проверенные практики безопасной и эффективной работы агентов с Git нужно добавить в Vanguard: ветки, worktree, ownership, коммиты, интеграция, review, push и восстановление?

## Scope and exclusions

- Scope: agent-operated Git workflows in a local multi-worker harness, including repository state
  inspection, branch/worktree isolation, file ownership, commit boundaries, merge/rebase and
  conflict handling, review/gates, push/remote safety, and recovery after interrupted work.
- Scope also includes durable evidence and handoff practices that make Git actions auditable and
  resumable across context windows.
- Exclusions: generic Git tutorials, provider-specific CI configuration, release management beyond
  the Git boundary, credential provisioning, and claims about model quality or productivity that
  are not needed to define observable repository behavior.

## Subquestions and outputs

1. **State and isolation:** Which official Git primitives make agent work observable, isolated,
   and recoverable (status, diff, worktree, branch, reflog, clean/reset safeguards)? Output:
   candidate invariants and required pre/post checks.
2. **Integration and review:** Which GitHub/Git collaboration controls reduce accidental or
   unreviewed integration (pull requests, protected branches, rulesets, CODEOWNERS, required
   checks, signed commits where relevant)? Output: controls Vanguard can enforce locally and
   controls it can document as repository policy.
3. **Agent workflow:** What do credible agent-harness reports say about small tasks, explicit
   ownership, durable checkpoints, evidence, and human gates? Output: agent-specific operating
   rules mapped to Vanguard's existing worker/DAG model.
4. **Recovery and publication:** How should an agent safely resume, retry, resolve conflicts, or
   push after state changes? Output: decision table for pause/retry/merge/push and open risks.

## Completion boundary

The study is complete when each proposed rule has an observable behavior, a source-backed reason,
an identified enforcement point (controller, worker, repository policy, or human gate), and no
unresolved contradiction that would change the recommendation.

## Completion criteria

- Each substantive conclusion is linked to one or more source records and a specific locator.
- Contradictory or missing evidence and unresolved questions are made explicit.
- A reviewer can trace the synthesis back through claims to sources.

## Research owner and start date

- Owner: user
- Started: 2026-11-28T10:00:45.076521+00:00
