# Synthesis: official ub-mode evidence

## Findings

This study reviewed the public `unclebob/ub-mode` repository at pinned revision `3da62bf3fcfd2034de41f30d920d2739e566171f` on `master`. Official repository metadata and the commit response identify the repository, branch tip, and 2026-11-02 commit date [C-001] [C-002]. The pinned license is MIT and requires retaining its copyright and permission notices when copying or adapting substantial material [C-003]. The exact upstream files and metadata are listed in `sources.jsonl` [S-001] [S-002] [S-003] [S-004] [S-005].

The skill targets code-change work and arranges it into three stages: make the change work, improve its design and verification, then follow practice guidance [C-004] [C-005]. In the first stage it favors a small solution, sound data shape, prerequisite work, test-first progress, design reconsideration for new requirements, and reducing complexity before adding behavior [C-006] [C-007] [C-008] [C-009] [C-024] [C-025]. It also gives a response to repeated failures built on one premise, recommends aiming at a checkable end state with reversible intermediate steps, and suggests building a tool from one manual example when work is not obvious [C-026] [C-027] [C-028]. Architecture advice covers domain structures, external-data boundaries, types, idempotency, and ownership of mutable state [C-010] [C-011] [C-012] [C-013] [C-029].

The second stage emphasizes reproducing causes, checking small units, testing observable behavior, and preserving behavior while refactoring [C-014] [C-015] [C-016] [C-020]. The upstream skill names Crapper, Dryer, and Mutator and states particular quality guidance [C-017] [C-018] [C-019]. Those tool names and values are observations about upstream wording, not evidence that the tools are installed or that the thresholds are generally effective. Practice guidance includes reasoned logs, context management, cautious worktree cleanup, and a commit/push sequence [C-021] [C-022] [C-023] [C-030].

## Adaptation implications

For Vanguard, keep the three-stage structure and paraphrase the engineering practices in original wording. Use the existing Vanguard task plan, bounded paths, and executable acceptance checks to make progress reviewable. For behavior changes, prefer an observable failing example, the smallest fix, then checks and refactoring. Check inputs at boundaries, use local domain terms, and preserve explicit state ownership. Tool-specific steps must run only when the exact companion tool is already present. Do not present upstream CRAP or duplication values as independently validated standards, and do not invent a numeric mutation threshold. Defer commits, pushes, cleanup, and working-copy protection to `AGENTS.md`, `docs/GIT-FOR-AGENTS.md`, and the applicable approval gates.

## Limits

The evidence base is one official repository, one skill file, its license, and GitHub metadata for one commit. It establishes the content and provenance of upstream instructions; it does not test effectiveness, completeness, empirical validity, or universal applicability. There is no independent evidence review in scope. The mutation-testing instructions contain no numeric threshold.

## Next action

Use this handoff to build the Vanguard-specific model-invoked `ub-mode` skill and its provenance/license records, preserving the exact repository and commit in `upstream.lock.json`.
