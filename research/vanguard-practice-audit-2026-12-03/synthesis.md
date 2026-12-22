# Synthesis

## Session status

The requested self-improvement audit is complete within the 120-minute work window. It reviewed the local learning loop, coordination contract, run/task evidence, and three project-related Codex chats. It created a research workspace and shared a read-only chat snapshot, then coordinated two active threads with user-authorized messages. This audit changed no product code, learning data, trusted instructions, skills, shared memory, or Git refs. It did not run tests or live model benchmarks.

## What already works

- The learning loop is bounded: a signal must repeat across separate runs before a proposal is created; proposals require human review before project-memory promotion; trusted source and skills are never edited automatically. [C-001]
- Vanguard coordinates work launched through its controller using literal path leases, separate integration worktrees, expiry, and owner-bound release. Tests cover overlap, parallel disjoint paths, expiry, and release ownership. [S-004]
- The Codex app exposes thread discovery, read, wait, and user-authorized messaging. This session used those tools to connect two active project threads through a temporary message bridge. One thread acknowledged the learning-loop issue and agreed to keep it outside its active M6 code scope. [C-006]

## Evidence-backed gaps

### Coordination follows worktree paths, not the shared Git repository

`_git_root()` resolves a linked worktree's own top-level path; `_repo_key()` hashes that resolved path. The coordination implementation therefore gives different keys to two linked worktrees even when `git rev-parse --git-common-dir` is the same. In this session, `vanguard-harness` and `vanguard-harness-outcomes-2026` share one common Git directory but have different worktree roots. The second project status had no claims, and its M6 run state was `failed`, so this is a code-verified risk rather than an observed simultaneous lease conflict. [C-010]

**Next implementation increment:** key controller leases by the common Git directory for linked worktrees while keeping separate clones isolated. Acceptance should use two linked worktrees: a claim acquired from one is visible from the other; overlapping paths conflict; disjoint paths can run; expiry and owner-only release still work; a separate clone remains isolated. [C-007]

### Active Codex threads are outside Vanguard's run registry

Vanguard does not inventory every Codex app thread. The live snapshot showed two active threads for this project while the main project registry had no active claims. The current M6 run illustrates the boundary: `.vanguard/runs/m6-measure-controller-01/state.json` contains run `2701988902a2` with status `failed`, but `vanguard_list_tasks()` for that worktree returns no saved tasks while its Codex thread remains active and edits the integration worktree. This may be an intentional standalone benchmark workflow; the thread was asked to label it explicitly. The current message bridge helps people share context but does not reserve paths. [C-005] [C-006] [C-011]

After fixing shared identity for linked worktrees, a later opt-in client-registration seam could expose an opaque thread ID, repository, base OID, write paths, and bounded lease through project status. Implement it only after confirming the Codex client can supply stable identity and renewal/release events; never infer registration from a title. [C-007]

### A preserved learning proposal may look actionable when it is not

The current report has five runs, three failures, no repeated signals, and one historical `unknown` proposal with evidence from three failures whose actual task IDs are known. The regression test intentionally preserves that proposal byte-for-byte and still surfaces it in `pending_proposals`. Current review code checks that each evidence task ID maps to the proposal task title. The inference is that this legacy item is displayed as pending but cannot be approved or rejected; no review operation was attempted. [C-002] [C-003] [C-004]

**Next learning step:** preserve the historical proposal and evidence, but distinguish actionable proposals from historical/unreviewable ones in the report. Add a human-only archive/dismiss state that never writes memory. Cover a legacy unknown proposal, a valid reviewable proposal, refresh idempotence, and project isolation. [S-002]

### Dirty-tree planning has a documented barrier

A prior audit observed that `prepare_task` refused a dirty tree before planning. That is a historical observation from a different HEAD and status, not reproduced in this session. The initial checkout snapshot for this audit had 21 dirty entries, including this audit workspace, and three planned tasks, two with overlapping `src/vanguard/` declarations. Those counts are point-in-time evidence, not a current status claim. [C-008] [C-009]

### Windows status can mark a live worker interrupted

`task_status()` reads the run state and, when it sees `running`, calls `_pid_is_running(job/worker.json)`. The helper uses `os.kill(pid, 0)`. On this Windows host, live worker PID 24252 makes that call raise `WinError 87`, so the helper returns false and the MCP summary says `interrupted` even though the job lifecycle and run state remain `running`, the coordination lease is active, and the process is alive. This reproduces a Windows false interruption. A retry or resume based only on the summary could overlap live work; the current lease is the stronger signal. [C-017] [C-018]

**Next implementation increment:** use a Windows-compatible liveness check and distinguish `unknown` from `dead`; ensure a live worker remains `running` in public task status and cannot be retried while its owner-bound lease is active. Verify with a live worker, an exited PID, and active/expired lease cases.

## Cross-chat progress

- «Сравнить free-cloude-code и Vanguard» completed a comparison and clarified that Free Claude Code is a separate provider/router product, not official Anthropic Claude Code. Its research was shared as context with the Claude Code task without treating it as official SDK evidence.
- Claude Code / FCC thread: original task `ebf5fe189dd0` is `failed` (`claude-sdk` merged, `claude-profile` failed), with integration base `63b8328896dc4365ee7c42178dd6f5827dee2f06`. FCC follow-up task `769371dba961` completed; all three tasks merged into clean candidate `fd1ed763a8dc9623eae7b026b5e689ea860c4f90`, and its 12-path claim was released. Attempt 1 and 2 acceptance failures were traced by the author to nested Git/worktree tests under `pythonw.exe`; attempt 3 passed controller checks under `python.exe`. Review-fix task `31660d5542a4`, marked moderate risk with `human_gate_required=true`, is also complete. Attempt 1 failed after worker completion when Git's post-worker snapshot exited `3221225786`; the worker reported 25 tests passed, but controller acceptance did not run. Attempt 2 merged commit `7fc25cf7000901f35293d90404831456b1615f12` into isolated follow-up integration commit `a1701a4ec0890a770ea10f521d1c7d666c572891`, based on `fd1ed763`. Only the five declared paths changed. Direct controller evidence: 106 focused tests passed, Ruff passed, and `git diff --check` passed. A prior audit finding that the FCC token regex rejected `_` was false: its class already includes underscore. The follow-up added a regression using `fixture_fcc-token` and checks the Authorization header and secret-safe output. The actual source behavior change rejects reserved runtime-variable names as Claude `key_env`. Its claim is released. The original FCC candidate remains clean at `fd1ed763`; the follow-up candidate is a separate branch/worktree and was not promoted into the user branch or M6. `vanguard_task_status` again showed a false `interrupted` while attempt 2 was active. M6 still requires its separate integration/release review. `runner.py`, `agents.py`, and `learning.py` remain outside the FCC follow-up paths.
- «Оценить Vanguard Harness на 2026 год» remains active. Its M6 integration branch is at clean commit `91a5ca9c1211f221d58ee5f571a5586fc6a1937a` (`perf: avoid redundant revision scan after reusable checks`). The run state is `failed` because `release-diagnostics-docs` attempt 2 had a write-scope violation in `tests/test_mcp_server.py`; a separate final gate says `accepted_with_followup` and `release_claim=false`. The thread reports 21.43% median integration-check improvement, 10.25% end-to-end improvement, 18/30 possible reuses, full pytest **451 passed, 3 skipped, 5 subtests, exit 0**, Ruff/demo/diff-check passed, and live UI 2/2. It did not run a live-model benchmark on `91a5ca9`; an earlier paired report on `f57aa9ab` retains 8 quality failures. Treat this as code/controller acceptance with follow-up, not release clearance. The thread acknowledged the learning-loop finding and kept it outside M6 code.
- A shared read-only snapshot is in `notes/chat-observations.md`. Both active threads were sent its path; they should not edit it. Messages also flagged the `runner.py` overlap and linked-worktree registry boundary.
- The first read-only review of the FCC validator incorrectly concluded that `src/vanguard/fcc_models.py:88` excluded `_`. The character class `[A-Za-z0-9._~+/-]` already includes underscore, as required by RFC 6750 §2.1. The peer caught the misread; attempt 2 changed the synthetic fixture to `fixture_fcc-token` and checks the Authorization header plus secret-safe output. No regex source change was needed. [C-032]

## Limits and next action

Main FCC run `ffb643ac50c6` is complete at clean candidate `fd1ed763`. Review-fix task `31660d5542a4` is complete at separate clean integration commit `a1701a4`, with the 5-path change and focused acceptance evidence recorded above. Its claim is released. The M6 coordination registry currently reports no claim, but M6 still has no release claim; its candidate remains separate. The unknown learning proposal remains a code-based inference because no review operation was attempted. No product code, memory, or trusted policy was changed by this audit.

**Next action:** the audit has no active worker or integration step. The strongest next code increment is a narrow Windows process-liveness fix: preserve `running` for a verified live owner, represent inconclusive PID checks as `unknown`, and block retry/resume while an owner-bound lease is active. Separately, key coordination by common Git directory so linked worktrees can see shared claims, and make all run records discoverable even when the saved-task registry is empty. Keep the FCC follow-up candidate and M6 candidate separate until their owners perform the distinct review and release gates.
