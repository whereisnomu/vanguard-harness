# Official source review notes

Accessed 2026-12-09. Scope remained limited to GitHub's official `unclebob/ub-mode` repository, its pinned files, and GitHub's API metadata for that same repository.

## Repository and revision observations

- The official repository API reports `full_name: unclebob/ub-mode`, `private: false`, `default_branch: master`, and `pushed_at: 2026-11-02T15:08:31Z` ([metadata](https://api.github.com/repos/unclebob/ub-mode)).
- The official `master.patch` endpoint identifies the branch-tip commit as `3da62bf3fcfd2034de41f30d920d2739e566171f`, authored by Robert C. Martin and dated 2026-11-02, with subject “Add MIT license” ([patch response](https://github.com/unclebob/ub-mode/commit/master.patch)). The immutable [commit page](https://github.com/unclebob/ub-mode/commit/3da62bf3fcfd2034de41f30d920d2739e566171f) confirms the short SHA, subject, parent, and LICENSE change. Because repository metadata reports no push later than Nov. 2, the review treats this as the master tip at access time. That current-tip conclusion is an inference from the branch-tip patch and repository metadata.
- The pinned skill file is available at [SKILL.md](https://raw.githubusercontent.com/unclebob/ub-mode/3da62bf3fcfd2034de41f30d920d2739e566171f/SKILL.md). Its frontmatter describes its invocation, and its body has three ordered headings: “First Make it Work,” “Then Make it Right,” and “Practice.” The notes and claim ledger paraphrase those sections.
- The pinned [LICENSE](https://raw.githubusercontent.com/unclebob/ub-mode/3da62bf3fcfd2034de41f30d920d2739e566171f/LICENSE) begins “MIT License,” names Robert C. Martin in a 2026 copyright notice, grants broad use rights, and requires retaining copyright and permission notices in copies or substantial portions.

## Practice observations

The skill describes a smallest-change and TDD workflow; first-principles redesign; domain modeling, boundary checks, types, idempotency, and shared-state ownership; root-cause repair; small checked units; behavior-facing tests; tool-specific complexity, duplication, and mutation gates; behavior-preserving refactoring; and practice guidance for logs, context, worktree cleanup, and commit/push order. Atomic source-linked claims are in `claims.jsonl`; each points to a source ID and exact heading or file locator.

## Evidence limits

This is one agent-skill document and one pinned revision. It establishes what upstream instructs, not that any practice or numeric gate improves outcomes, applies to every codebase, or is safe to enforce unconditionally. The `CRAP < 10` and Dryer `rank 0.8 or above` values are recorded only as values stated by the source; the skill supplies no empirical validation for them. The mutation section gives no numeric score threshold. A Vanguard adaptation should call each companion tool only if that exact tool is already available, and should defer commit, push, cleanup, and working-copy decisions to project instructions and approval gates. Those adaptation notes are inferences for the next task, not additional upstream claims.

No book text was used.
