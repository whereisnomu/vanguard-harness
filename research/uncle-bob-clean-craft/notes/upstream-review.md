# Official source review notes

Accessed 2026-12-10 in Europe/Moscow. Scope remained limited to GitHub's official `unclebob/ub-mode` repository, its pinned files, and GitHub API metadata for that repository.

## Repository and revision observations

- Official repository metadata reports `full_name: unclebob/ub-mode`, `private: false`, `default_branch: master`, and `pushed_at: 2026-11-02T15:08:31Z` ([metadata](https://api.github.com/repos/unclebob/ub-mode)).
- The official `master.patch` endpoint identifies commit `3da62bf3fcfd2034de41f30d920d2739e566171f`, authored by Robert C. Martin and dated 2026-11-02. The immutable [commit page](https://github.com/unclebob/ub-mode/commit/3da62bf3fcfd2034de41f30d920d2739e566171f) confirms the short SHA, subject, parent, and LICENSE change. Because repository metadata reports no push later than Nov. 2, the review treats it as the master tip at access time; this conclusion is an inference from the branch-tip patch and repository metadata.
- The pinned skill is [SKILL.md](https://raw.githubusercontent.com/unclebob/ub-mode/3da62bf3fcfd2034de41f30d920d2739e566171f/SKILL.md), reviewed in full. Its source-linked claims are in `claims.jsonl`.
- The pinned [LICENSE](https://raw.githubusercontent.com/unclebob/ub-mode/3da62bf3fcfd2034de41f30d920d2739e566171f/LICENSE) is MIT, names Robert C. Martin in a 2026 notice, grants broad use rights, and requires retaining copyright and permission notices in copies or substantial portions.

## Practice observations

The source covers a small-change/TDD sequence; data-first design and shared-state choices; first-principles redesign; a response to repeated fixes based on one premise; reducing complexity; checkable outcomes and reversible intermediate work; tool building from one manual unit; domain, boundary, and type guidance; idempotency; root-cause repair; small checked units; behavior-facing tests; tool-specific complexity, duplication, and mutation guidance; behavior-preserving refactoring; action/context logs; worktree cleanup; and commit/push practice. Claims `C-004`–`C-030` record the observations atomically and link them to the pinned source.

## Evidence limits

This is one agent-skill document and one pinned revision. It establishes what upstream instructs, not that any practice or numeric gate improves outcomes, applies to every codebase, or is safe to enforce unconditionally. The `CRAP < 10` and Dryer `rank 0.8 or above` values are recorded only as source-stated values; the skill supplies no empirical validation for them. The mutation section gives no numeric score threshold. A Vanguard adaptation should call each companion tool only if that exact tool is already available, and defer commit, push, cleanup, and working-copy decisions to project instructions and approval gates. Those adaptation notes are inferences, not additional upstream claims.

No book text was used.
