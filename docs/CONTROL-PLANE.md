# Durable launch envelope

Set `VANGUARD_CONTROL_PLANE=1` in the environment of an ordinary `vanguard run` or launcher
process. New runs default to off. The launcher inherits the flag when it calls the CLI in-process
or starts its subprocess. Planning and approval still precede the launch.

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
seam. The envelope describes the launch. Per-call policy decisions and accounting are a
separate task.

## Version 1 contract

The durable run directory contains one atomic `envelope.json` with `version` and a `tasks`
object keyed by task ID. Each task contains the following fields.

| Fields | Values |
| --- | --- |
| `version`, `policy_version` | Integer `1` |
| `run_id`, `task_id` | Runner-generated ID and validated plan task ID |
| `goal_sha256`, `spec_sha256` | SHA-256 of each validated plan value encoded as canonical JSON. The encoder uses UTF-8, sorted object keys, compact separators, literal Unicode, and no trailing newline. Arrays retain their order and strings retain their exact contents. The goal hash uses the original plan goal, including runner defaults, before lifecycle transitions. |
| `risk_tier`, `data_class` | Plan risk tier, default `unassessed`. Data class defaults to `unclassified` and also accepts `public`, `internal`, `confidential`, or `restricted`. |
| `allowed_paths`, `allowed_tools` | Literal writable paths from the plan and sorted tool names. Paths use canonical repository-relative POSIX spelling. Directory prefixes retain a trailing slash. Path resolution must stay inside the worker worktree. |
| `backend`, `provider`, `model`, `model_version` | Configured identifiers from the effective route. Each omitted identifier is JSON `null`, including a model selected dynamically by a provider. Endpoints, credentials, prompts and check commands are excluded from the envelope. |
| `budgets` | `check_timeout_seconds` and `worker_timeout_seconds` are finite numbers in 0.001–86,400. The local worker timeout describes each HTTP request, and CLI worker timeouts describe the worker subprocess. `max_retries` is an integer from 0–1,000 or `null` for the existing manual retry behavior. `max_cost` is a finite amount in USD from 0–1,000,000 or `null` if unspecified. Cost is recorded as a budget for later accounting. |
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
