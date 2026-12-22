# Vanguard context lifecycle audit

Audit date: 2026-12-10. This is a read-only inspection of six files: `src/vanguard/agents.py`,
`src/vanguard/sessions.py`, `src/vanguard/runner.py`, `docs/specs/durable-local-workers.md`,
`docs/WORKFLOW.md`, and the existing `research/agent-harness-lifecycle-2026/notes/long-running-agents.md`.
Line references below are to the inspected checkout on this date. This note records code/document
observations separately from design interpretation; it does not claim that a model was run.

## Observed context path

`runner.py` builds the task context from the current plan spec, controller-owned goal fields, run and
attempt identifiers, timeout/cancellation/report callbacks, selected skills, and up to three
recalled project-memory facts (`runner.py:427-440`). If memory recall is degraded, the controller
records a `memory_degraded` event. `messages_for` creates a task-specific two-message seed, includes
applicable `AGENTS.md` content up to 16,000 characters, a 4,000-character spec excerpt, the complete
task object, and the selected memory facts; it tells agents to verify memory against current files
and says the current specification wins (`agents.py:305-351`). No parent Codex Desktop transcript
is passed through this runner context.

The built-in `LocalWorker` has explicit rollover. It uses a configured or discovered model context
length where available, reserves generation/tool space, estimates input size in UTF-8 bytes rather
than with a tokenizer, caps each context at a turn budget, and limits the number of sessions
(`agents.py:384-412, 438-470`). It archives each prior message window, then starts from the original
seed plus a compact handoff; it does not append the whole prior window to the next one
(`sessions.py:228-250`). Large tool results are visibly truncated in active messages, while the
journal/checkpoint artifacts remain on disk (`sessions.py:122-146`). Repeated lack of observable
progress causes a pause (`sessions.py:228-254`).

The LocalWorker handoff contains the agent's short progress notes, up to six recent failures, the
last 24 observed file paths, and up to eight recent actions. It labels these as observations, tells
the next context to inspect files, and requires checks to be rerun against current files
(`sessions.py:185-226`). The checkpoint binds the task/spec fingerprint to the same worktree and
stores generation-aware check results; interrupted checks with unknown outcomes stop for inspection
(`sessions.py:46-77, 122-183`).

For `CodexWorker`, Vanguard launches a new `codex exec --ephemeral` process with a task-specific
prompt on stdin and saves the command result under run evidence (`agents.py:791-826`). This gives
the harness control over the input it assembles for that worker invocation. The code does not
implement rollover inside Codex or inspect Codex's private internal context. The same task prompt
contains the generic instruction to use `read_context(document='spec')`, but that tool is part of
the LocalWorker tool loop; `CodexWorker` is a CLI invocation instead (`agents.py:305-351, 791-824`).
That route-neutral instruction is a mismatch: an external worker may need to locate its spec through
ordinary workspace files rather than a LocalWorker tool.

Task evidence records the worker result, pre/post Git snapshots, controller-run acceptance checks,
and a bounded Codex repair attempt when configured (`runner.py:412-424, 454-525`). LocalWorker also
writes a trace with model, per-call usage, tool events, and number of context sessions
(`agents.py:417-422`). The inspected code does not add a purpose-built context manifest that lists
the exact prompt components, the context sources/versions selected, which content was omitted or
truncated, or how the model used those facts. The LocalWorker checkpoint does retain messages and
window archives, but those are not a semantic verification that the right evidence survived.

## Controls, gaps, and bounded recommendations

| Existing control (observed) | Gap or limit (interpretation) | Safe bounded proposal | Observable acceptance |
|---|---|---|---|
| Each task receives a bounded task prompt rather than the complete Vanguard chat; Codex CLI is launched with `--ephemeral` (`agents.py:305-351, 791-824`). | This bounds what Vanguard sends, but cannot reset or inspect the user's parent Codex Desktop conversation or assert how Codex internally compacts an invocation. | Treat the active user chat as intake only. Carry approved goal/spec/checks and a durable checkpoint into each worker call. Never treat a chat recap as the authority for task state. Make the full-spec retrieval instruction backend-specific; only LocalWorker should be told to call its `read_context` tool. | A fixture of each backend's assembled request shows the current goal/task/checks and correct retrieval route, contains no prior unrelated chat, and points to a durable source for omitted detail. |
| LocalWorker makes fresh contexts after turn/size pressure; archives prior messages, passes a new handoff, uses a discovered/configured capacity when possible, and pauses after repeated no-progress (`agents.py:384-470`; `sessions.py:228-254`). | The byte estimate and conservative reserve are capacity safeguards, not a measured point where answer quality starts to degrade. The same context budget cannot guarantee evidence use; there is no universal safe threshold in this audit. | Keep capacity limits as a backstop. Add a task-specific context handoff contract and evaluate it on a frozen failure case where the decisive evidence first appears before rollover. Preserve the evidence path/version and accepted/rejected status, not merely a generated summary. | Resume on the frozen case retrieves the same decisive evidence and rejected-workaround reason; checks still run on the current file generation. A negative case pauses when the evidence is absent or conflicting. |
| Handoff notes, recent failures/actions and observed file paths are bounded; tools/checks are journaled and earlier windows can be reread (`sessions.py:74-75, 118-146, 185-226`). | The handoff's observations are not validated for truth or completeness. The action/failure excerpts are tail-limited; if an older decisive result is omitted, the model must know to retrieve the full history. Paths alone do not identify a source version or prove a claim. | Define required handoff fields at a controller boundary: active task/goal revision, current worktree/HEAD or file generation, verified results with evidence paths, explicit rejected approaches and reasons, unresolved uncertainty, and one executable next action. Keep full records outside the active prompt; retrieve on demand. | A machine-checked handoff rejects missing task/next-action/evidence fields; a resume scenario proves that the worker can reopen an older referenced result. Rejected approaches retain their reason and cannot be mistaken for current instructions. |
| Checkpoints bind spec/task and worktree; writes, checks, recoveries and context rollover are recorded. Unknown interrupted checks are not silently replayed (`sessions.py:46-77, 122-183`). Controller acceptance and integration checks are separate from worker claims (`runner.py:478-525, 536-582`). | Durable state protects continuity and Git correctness, but current evidence is not a focused replay of a failed model decision. A passing check cannot show that the model attended to every relevant instruction or that a stale fact did not influence it. | When a specific context-related mistake occurs, capture a privacy-safe request manifest (component IDs/hashes, model/backend/version when available, source/checkpoint revisions, estimated size, and omission/truncation markers). Reproduce the decision offline with the same requirements and authoritative evidence, then compare the focused handoff. Do not retain hidden reasoning or place raw secrets in logs. | The manifest identifies which expected evidence arrived and its version; a read-only replay distinguishes absent/stale evidence from model misuse. No success claim is made from token count alone or one lucky rerun. |
| Repeated identical LocalWorker check failures trigger read-only inspection and a structured `reframe`; Codex/Hermes receive only a recommendation (`docs/WORKFLOW.md:84-104`). | This gate targets repeated check-loop behavior, not all semantic context failures; the structured proposal's truth and suggested distinguishing check are not automatically verified. | Keep this as a narrow stop rule. For Codex/Hermes, use controller-observed failures to request a changed evidence/check path, and keep acceptance decisions with the controller. Do not infer that a prompt asking the model to “think again” fixes context quality. | A repeated failure cannot cause an unbounded same-action loop; the next attempt records a materially changed action or pauses for review. |

## Scope boundary and conclusion

Vanguard can enforce its own task packet, project memory scope, evidence references, context rollover,
checkpoint state, worker permissions, and acceptance/recovery gates. Its current Codex adapter starts
an ephemeral task invocation and saves the invocation result, but neither this adapter nor the
inspected files can inspect or rewrite the user's parent Codex Desktop history. User-facing
guidance can recommend opening a fresh chat from a durable Vanguard checkpoint when the conversation
itself becomes hard to track; that is a client workflow choice, not a controller-enforced guarantee.

The current LocalWorker already addresses overflow and cross-window continuity more carefully than
simple prompt truncation. The strongest next step is therefore to make evidence selection and
handoff completeness observable, and then evaluate a concrete reproduced failure. Avoid adding a
universal token cutoff or declaring that a short summary prevents context rot. The existing
long-running-agent research independently reaches the same engineering distinction: durable project
state, focused retrieval, explicit next actions, and local measurement are separate jobs
(`research/agent-harness-lifecycle-2026/notes/long-running-agents.md:75-97`).

## Follow-up run audit (2026-12-10)

The saved task `2cb0febe9f5e` was approved and launched, but its first task contains a separate
instruction to obtain a human gate before editing spec-selection or launch-boundary code. Hermes
inspected the active run and proposed validating run identity and spec revision before dispatch,
keeping LocalWorker on `read_context(document='spec')`, and sending the full spec to Codex and Hermes
through their existing stdin routes. It made no changes and requested that specific approval. The
user explicitly approved this transport and fail-closed validation contract in chat on 2026-12-10.
The next canonical task context must carry that approval so the worker does not have to infer it
from parent chat or ask for the same gate again.

The run ended with `worker-spec-access` failed and its dependent documentation task blocked. The
controller's pytest and Ruff acceptance checks could not start because the worker created none of
the declared files. This is a failed attempt, not implementation evidence. The run state, worker
evidence, and check results are in `.vanguard/runs/2cb0febe9f5e/`; the relevant records are
`SPEC.md`, `state.json`, `evidence/worker-spec-access-1.json`,
`evidence/hermes-worker-spec-access-1.json`, and `evaluation/worker-spec-access/1.json`.

Local CLI help independently confirmed Hermes `chat --query-file -` accepts stdin and Codex `exec`
reads its prompt from stdin. This was a local interface check only; neither provider was invoked.
The remaining action is to prepare a fresh canonical plan which records the approved decision,
then implement and verify it. Local help remains interface evidence only; it is not evidence of
live-provider behavior.

## Implementation and verification follow-up (2026-12-10)

The approved contract was implemented on `vanguard/dc298ab3979d/integration`. Commit `0e95440f`
adds controller validation of run identity, plan revision, and the complete published `SPEC.md`
before each worker invocation. LocalWorker receives the validated snapshot through its registered
`read_context(document='spec')` tool; Codex and Hermes receive it on stdin through their existing
CLI routes, with Hermes preflight preserved. The check is inside the repeated worker invocation,
so Codex verification repair is checked again. `tests/test_context_integrity.py` passed all 32 cases,
including launch-boundary fixtures, invalid identity/revision/content, and LocalWorker rollover.

Commit `c04c1767` adds `docs/specs/context-integrity.md` and the orchestration-skill pointer to it.
The original documentation worker attempt remains recorded as a failed historical event in
`.vanguard/runs/a8372c5af632/state.json` and its recovery evidence: its checkout could not write
`.agents/skills` and did not contain the staged research workspace. The current task state is merged
by controller recovery at `c04c1767`; the original worker attempt remains visibly failed rather than
being presented as worker success. The saved run was resumed to execute its complete integration
check set, and its final status is `complete` with all four checks passing. Details are in
`.vanguard/runs/a8372c5af632/evidence/controller-recovery-final.json`.

Final integration checks: 456 passed, 3 skipped; Ruff passed; the skill link resolved; and
`git diff --check` passed. The saved run used a per-resume timeout of 900 seconds because the full
suite took 493 seconds on this machine while the project default is 120 seconds. It needed temporary
junctions from the integration worktree to the already installed project-local Codex CLI and Python
environment because ignored `.tools` and `.venv` contents are not copied into Git worktrees; the
junctions and temporary config were removed afterward. The integration checks made no live-provider
validation call; they exercised a local `codex login status` check and synthetic adapter fixtures.
Provider-backed workers were used to implement the change: one Hermes attempt and two Codex CLI
worker runs. The [Codex CLI usage report](../../../.vanguard/runs/a8372c5af632/evidence/usage-report.json)
records 5,481,721 cumulative input tokens (5,377,920 cached), 21,907 output tokens, and 6,223
reasoning tokens across two reported model turns. Hermes usage is not available in that report.
The counters include saved failed attempts, are not a subscription meter, and do not establish live
model compliance or context-quality improvement.

## Reviewed files

- `src/vanguard/agents.py:305-351, 384-517, 791-826`
- `src/vanguard/sessions.py:46-77, 118-183, 185-254`
- `src/vanguard/runner.py:412-525, 536-582`
- `docs/specs/durable-local-workers.md:1-29`
- `docs/WORKFLOW.md:69-104`
- `research/agent-harness-lifecycle-2026/notes/long-running-agents.md:10-97`
