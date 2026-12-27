# Vanguard control plane: durable launch and dispatch evidence

Размер задач и результаты сравнения времени и токенов описаны в
[заметке о производительности](PERFORMANCE.md).

Every run keeps the existing P0 `run-envelope.json` and `control-plane.jsonl` metadata contract.
Set `VANGUARD_CONTROL_PLANE=1` in the environment of an ordinary `vanguard run` or launcher
process to enable the stricter P1 task envelope and dispatch journal described below. New runs
default to P0-only, so the existing workflow remains compatible. The launcher inherits the flag
when it calls the CLI in-process or starts its subprocess. Planning and approval still precede
the launch.

## Call path and coverage

`launcher.execute_request` prepares and approves a plan, then calls `execute_prepared_plan`.
That function invokes `cli.main` or starts `python -m vanguard.cli run`. Direct CLI `run`
and `resume` both construct `Orchestrator`. Under `RunLock`, initialization creates or
validates the envelope before the scheduler calls `prepare` and submits `perform`. The
shared worker seam is `Orchestrator.perform` → `self.worker(task, directory, context)`.
At that seam the task carries the saved writable paths and the context carries its envelope
and attempt number.

| Route | Dispatch within Vanguard |
| --- | --- |
| Local HTTP | `LocalWorker.__call__` may probe loaded context through `ChatClient.loaded_context`, then calls `ChatClient.complete` for model turns and `LocalWorker.dispatch` for requested tools. The context probe, model discovery, and chat completions reach HTTP through `ChatClient.request`. The envelope lists the tool names exposed by `tools_for(task)`, including skill-specific tools. |
| Codex CLI | `CodexWorker.__call__` invokes `process.run` for `codex exec`. Internal model calls and tools run inside that subprocess. |
| Hermes CLI | `HermesWorker.__call__` runs Hermes preflight and invokes `process.run` for `hermes chat`. Internal model calls and tools run inside that subprocess. |
| Direct runner with an injected worker | The runner saves the envelope and passes it to the callable. Callers can supply effective role routes with `worker_routes`. |

All routes receive a launch envelope. For opaque or unspecified backends, `allowed_tools`
is empty because Vanguard supplies no in-process tool list. Planner calls, worker-internal
subprocess activity, Git operations, and controller check commands sit outside this envelope
seam. The sections below describe policy decisions and accounting.

## Version 1 contract

With P1 enabled, the durable run directory contains one atomic `envelope.json` with `version` and a `tasks`
object keyed by task ID. Each task contains the following fields.

| Fields | Values |
| --- | --- |
| `version`, `policy_version` | Integer `1` |
| `run_id`, `task_id` | Runner-generated ID and validated plan task ID |
| `goal_sha256`, `spec_sha256` | SHA-256 of each validated plan value encoded as canonical JSON. The encoder uses UTF-8, sorted object keys, compact separators, literal Unicode, and no trailing newline. Arrays retain their order and strings retain their exact contents. The goal hash uses the original plan goal, including runner defaults, before lifecycle transitions. |
| `risk_tier`, `data_class` | Plan risk tier, default `unassessed`. Data class defaults to `unclassified` and also accepts `public`, `internal`, `confidential`, or `restricted`. |
| `allowed_paths`, `allowed_tools` | Literal writable paths from the plan and sorted tool names. Paths use canonical repository-relative POSIX spelling. Directory prefixes retain a trailing slash. Path resolution must stay inside the worker worktree. |
| `backend`, `provider`, `model`, `model_version` | Configured identifiers from the effective route. Each omitted identifier is JSON `null`, including a model selected dynamically by a provider. Endpoints, credentials, prompts and check commands are excluded from the envelope. |
| `budgets` | `check_timeout_seconds` and `worker_timeout_seconds` are finite numbers in 0.001–86,400. The local worker timeout describes each HTTP request, and CLI worker timeouts describe the worker subprocess. `max_retries` is an integer from 0–1,000 or `null` for the existing manual retry behavior. `max_cost` is a finite amount in USD from 0–1,000,000 or `null` if unspecified. See Budget enforcement and cost completeness below. |
| `rollback_target` | Original repository base commit OID for controlled recovery |

The optional top-level plan object `control_plane` accepts `data_class`, `max_retries`,
and `max_cost`. The controller's existing check timeout and the effective worker profile
supply the time limits.

## Resume, retry, and flag changes

The runner binds the envelope and effective routes to checksums in `state.json`. Each prepared
task records its envelope checksum alongside the attempt number. Resume validates the envelope
against the original run, plan, and effective routes before scheduling. The normal resume
path keeps the saved worktree and attempt when a checkpoint exists. `resume --retry-failed`
creates a new attempt with the same envelope, subject to the retry budget. The CLI reuses the
effective worker routes from the enabled launch, including explicit launch overrides.

With the flag unset, resume follows the mode saved at launch. Explicit `0` permits legacy
resume. Explicit `1` on a legacy run and explicit `0` on an enabled run both fail before
worker dispatch. Start a new run to switch modes. An enabled run with a missing, malformed,
changed, or mismatched envelope fails before dispatch and requires inspection of its durable
artifacts. Resume never regenerates the envelope. An interruption during initialization that
leaves an envelope without `state.json` has no resumable run state.

## Dispatch policy and evidence

Enabled runs write `dispatch.jsonl` at the durable run root. A run holds its normal
process lock, and a journal lock serializes appends from parallel tasks. The runner
flushes and syncs each decision before dispatch. A journal I/O error stops dispatch.
A missing journal on resume after initialization or an incomplete line requires
inspection before further dispatch.

| Record | Version 1 fields |
| --- | --- |
| All rows | `version`, `run_id`, `task_id`, `attempt`, `policy_version`, `correlation_id`, and `scope.envelope_sha256` |
| Decision | `kind: decision`, `operation`, allowlisted `tool` or null, `decision`, fixed `reason`, and `billable` |
| Result | `kind: result`, `outcome` (`returned` or `error`), allowlisted numeric `usage`, `usage_complete`, `price_reported`, and `cost_usd` |

The envelope hash resolves the declared scope without repeating paths or copying model
arguments. The correlation ID joins the attempt's decision, outcome and cost. A successful
dispatch appends a result, even when the worker later fails its acceptance checks. A
billable allow without a result contributes one unknown call, since interruption can
happen before dispatch or after an external service has acted. A denied or review-required
operation has a decision row and contributes no call to the cost totals.

The policy rejects tools outside the envelope's allowlist and local file reads and
writes outside the declared scope. File operations check both the requested path and the
resolved path. File listing returns names within that scope. Check tools select from the
supplied command list by index. Skill files and durable context have their own named
scopes. High risk, a plan requiring a human gate, and confidential or restricted data
produce `review_required`. The runner records deny, review and journal-write failures as
task failures. Dependent tasks become blocked through the existing dependency handling.
Normal resume leaves failed tasks alone. `resume --retry-failed` starts a new attempt and
applies the original policy again. To proceed after a policy review that changes the
plan or routes, use a new run with the reviewed inputs.

The journal covers the outer worker invocation, local HTTP context metadata and model
discovery, each local model completion, and each in-process model-requested tool. For
Codex and Hermes, the worker record covers the adapter invocation as a whole, including
its subprocess. The adapter's internal model calls and tools are opaque. Planner
requests, controller Git and acceptance checks, and actions within an approved tool such
as a check subprocess remain outside policy coverage. Scope is an application check.
Filesystem permissions and process isolation depend on the execution environment.

The new journal contains fixed enums, identifiers, hashes, boolean flags, and approved
numeric counters. It omits prompts, model text, tool arguments and output, endpoints,
credentials, and raw exception strings. Legacy artifacts such as plan JSON, worker
checkpoints, traces, Git snapshots, and check output retain their existing data handling.
Use synthetic input when sharing a run directory.

## Budget enforcement and cost completeness

- `check_timeout_seconds` bounds each configured acceptance check and tool-launched check.
  `worker_timeout_seconds` bounds each local HTTP request or the CLI worker subprocess
  according to its adapter. Neither timeout represents a whole-run time limit.
- `max_retries` bounds new attempts after the first. Continuing the same checkpoint and
  attempt does not consume a retry. Model turns and context windows follow their existing
  worker limits.
- `max_cost` is a per-task USD threshold across attempts. Before billable dispatch,
  known spend at or above the threshold produces deny. Prior unknown spend below the
  threshold produces review. A positive budget permits a first call with no observed
  spend. A single call can exceed the remaining amount, and opaque work can make several
  internal calls. The threshold therefore gates subsequent dispatch based on observations.

A model response can report `cost_usd` in its usage object. A finite, nonnegative reported
USD amount and valid total or paired prompt/completion token counts together establish
a known cost in this ledger. Zero is a known amount. Missing usage, absent price,
failed model requests, and opaque worker spend remain unknown. Provider-reported amounts
are observations and may differ from an invoice. Local orchestration, metadata and tool
rows carry no model charge in this ledger.

`state.json` and `vanguard usage <run-dir>` report `dispatch_cost`. The total includes
`known_usd` (null when no known charge exists), `known_calls`, `unknown_calls`, `complete`,
and `journal_write_failed`. The runner derives totals from unique dispatched decisions
and their results. Resume reads prior entries without re-adding costs from checkpoints.
New dispatches append new correlations, even within the same attempt.

## Acceptance

The ordinary CLI fixture verifies decisions on disk before model and tool dispatch,
scope denial, review, failed decision persistence, and off-mode compatibility. Checks
also verify correlation, retry and same-attempt continuation, known zero, missing usage
and price, and exclusion of synthetic sensitive markers from the journal. Run the fixture
alongside the envelope and usage suites before the controller's scope and security review.

Swarm is deferred because coordination and conflict handling would add complexity before
single-worker evidence coverage is established. Vector DB is deferred because this
workflow has no retrieval need. A learned router is deferred until Vanguard has its own
labels for route outcomes and a basis for evaluating routing decisions.


## Reconcile before recovery

Run `vanguard reconcile <run-dir>` with the run stopped. The JSON report compares
the saved plan, state, P0 evidence and, when expected, P1 task and dispatch evidence.
It reads the integration worktree at the absolute path recorded in `state.json`.
`expected_head` is the saved integration tip. `rollback_target` is the original base
commit recorded in the envelope. An unavailable value is reported as `null`.

| Decision and exit code | Operator action |
| --- | --- |
| `safe_to_continue` (0) | Review the run status and choose the normal next action. Use ordinary `resume` only if there is work to continue. Inspect failed tasks before requesting a fresh attempt. |
| `human_review` (1) | Keep a copy of the evidence. Locate the missing source or verify the uncertain operation using independent records. An unmatched billable allow can precede or follow an external effect. Confirm that effect before retrying. |
| `blocked` (2) | Stop continuation and preserve the original evidence. Compare the recorded and observed OIDs, route and scope digests, or damaged rows. Select a matching local backup and Git state, then rerun the drill before resuming. If the policy or budget must change, approve a new plan and start a new run. |

Use the original base OID to identify the intended recovery commit before making
any manual Git changes. Compare it with the recorded integration tip and preserve
work created after that base. Reconcile operates on the available local evidence
and has no view of provider billing or commands inside Codex/Hermes. It cannot prove
that a complete suffix was preserved when no independent record describes it.
See the [restore drill](../examples/CONTROL-PLANE.md#local-restore-drill) and the
[decision matrix](specs/control-plane-p0.md#read-only-reconciliation).
