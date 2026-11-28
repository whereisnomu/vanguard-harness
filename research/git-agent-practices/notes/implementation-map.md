# Local implementation map

Inspected on 2026-11-28. This note is a codebase assessment, not an external source claim.

Already present:

- `src/vanguard/runner.py`: clean user-tree preflight, per-task worktrees/branches, literal scope
  checks, controller-owned commits, merge checks, abort-on-failure, resume HEAD checks and final
  integration checks.
- `src/vanguard/agents.py`: workers are told not to commit; Codex workers run `git diff --check`.
- `docs/WORKFLOW.md`, `docs/ARCHITECTURE.md`, and `AGENTS.md`: bounded tasks, ownership,
  checkpoints and external-gate language.

Gaps worth documenting and, where low-risk, enforcing next:

- The Git-facing contract should name machine-readable status and pre/post OID evidence explicitly.
- Conflict, destructive recovery, and worktree cleanup need an agent-facing decision table.
- Push/PR/remote policy belongs behind a separate external-publication gate; local tests do not prove
  GitHub mergeability.
- A repository may add a CI workflow and CODEOWNERS, but branch protection/rulesets and signing
  require an explicit GitHub-account policy decision.
