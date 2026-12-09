# Synthesis: official ub-mode evidence

## Findings

This study reviewed the public `unclebob/ub-mode` repository at the pinned revision `3da62bf3fcfd2034de41f30d920d2739e566171f` on `master`. Official repository metadata and the commit response identify the repository, branch tip, and 2026-11-02 commit date [C-001] [C-002]. The pinned license is MIT and requires retaining its copyright and permission notices when copying or adapting substantial material [C-003]. The exact upstream files and metadata are listed in `sources.jsonl` [S-001] [S-002] [S-003] [S-004] [S-005].

The skill targets code-change work and arranges it into “First Make it Work,” “Then Make it Right,” and “Practice” stages [C-004] [C-005]. The first stage favors a small solution, test-first behavioral progress, reconsidering design for new requirements, reducing complexity, modeling domain rules, validating boundaries, idempotency, and clear ownership of mutable state [C-006] [C-007] [C-008] [C-009] [C-010] [C-011] [C-012] [C-013]. The second stage emphasizes reproducing causes, checking small units, testing observable behavior, and preserving behavior while refactoring [C-014] [C-015] [C-016] [C-020]. The upstream skill also mentions Crapper, Dryer, and Mutator, with specific quality guidance recorded as upstream claims [C-017] [C-018] [C-019]. Practice guidance includes reasoned logs, cautious worktree cleanup, and a commit/push sequence [C-021] [C-022] [C-023].

## Adaptation implications

For Vanguard, keep the three-stage structure and paraphrase the engineering practices in original wording. Tool-specific steps must run only when the exact companion tool is already present. Do not present upstream CRAP or duplication values as independently validated standards, and do not invent a numeric mutation threshold. Defer commits, pushes, cleanup, and working-copy protection to `AGENTS.md`, `docs/GIT-FOR-AGENTS.md`, and the applicable approval gates.

## Limits

The evidence base is one official repository, one skill file, its license, and GitHub metadata for one commit. It establishes the content and provenance of upstream instructions; it does not test effectiveness, completeness, empirical validity, or universal applicability. There is no independent evidence review in scope. The mutation-testing instructions contain no numeric threshold.

## Next action

Use this handoff to build the Vanguard-specific model-invoked `ub-mode` skill and its provenance/license records, preserving the exact repository and commit in `upstream.lock.json`.
