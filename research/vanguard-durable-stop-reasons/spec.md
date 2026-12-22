# Durable stop reasons and check budget

Worker base: `423234d4af79312b046035cb109afc5123de2c72` (clean, read-only check).
[Heartbeat controller evidence](../vanguard-durable-run-heartbeat/evidence.md#controller-verification)
records two acceptance failures (`124` at 120.125 s and 120.156 s), followed by the same 42 tests passing
in 174.05 s under an independent 300 s bound; the integration set passed in 164.72 s. This demonstrates
an inadequate check budget, not a defect in the candidate. Use 300 s per check, not per run, with existing
override precedence (`check_timeout` in TOML, `check_timeout_seconds` in the task envelope). API, Git,
coordination, and separately configured worker limits are out of scope.

## Internal ledger v1

`stop-reasons.jsonl` lives directly in the run directory. The controller appends one record per observed
terminal transition, under the existing run lock. Merely summarizing task stops in run status does not
create another stop. Resume/retry never reads the ledger. Append failures must not mask a runner outcome.
Do not record state inferred after a process dies, prior saved failures revisited on resume, or successes.

Fields: `version=1`, `run_id` (controller-generated 12 hex), `scope` (`task` or `run`), `task_id`
(only for task scope, validated plan ID), `attempt` (controller counter, 0 when never dispatched,
`null` for run scope), `status`, `reason`, `next_action`, and `error_type` (closed codes or `null`).
At most 512 bytes per record including newline; no prompt, command/output, exception message, or dynamic
exception type name. Nothing is added to state, events, CLI/MCP output, or Git contracts.

| Existing terminal branch | Scope / status | Reason |
| --- | --- | --- |
| `WorkPaused` | task / paused | `user_pause` from cancellation, `budget_or_stagnation` from a known budget/progress stop, otherwise `unknown` |
| `UncertainAction` | task / failed | `uncertain_effect` |
| RED/acceptance/merge-recheck stops | task / failed | `timeout` only with the existing structured timeout result, otherwise `unexpected_failure` |
| Generic task error | task / failed | `unexpected_failure` |
| Dependency propagation | task / blocked | `unknown` |
| Failed final checks | run / failed | `timeout` from the structured result, otherwise `unexpected_failure` |
| Existing run interruption handler | run / interrupted | `user_pause` for controller wait cancellation, otherwise `unknown` |

No changes to merge rollback, interruption propagation, task results, checkpoint layout, resume or
retry rules. A frozen legacy check budget must not invalidate a previously resumable defaulted envelope.

Acceptance: assert effective defaults and explicit override without waiting for timeout; assert exact
records and existing events/results; exercise a synthetic pause followed by same-worktree/same-attempt
resume and subsequent resume with nothing to append, and check explicit retry. Run the supplied checks
locally with a 300 s external acceptance bound. Leave commit and integration to the controller.
