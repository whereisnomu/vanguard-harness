# Context rot: evidence, limits, and Vanguard controls

## Executive synthesis

“Context rot” is a useful engineering label for reliability falling as the supplied context grows
or becomes harder to distinguish. It is not a standardized diagnosis or a single proven causal
mechanism. The evidence supports a narrower statement: models can miss or misuse relevant material
even when it fits in the declared context window, and the risk depends on the task, model, position,
and composition of the input. The reviewed research does not provide a universal message count,
token threshold, or guarantee that compaction alone prevents errors. [C-001](claims.jsonl) [C-002](claims.jsonl)

For Vanguard, treat active context as a per-task working set assembled from controller-owned state:
current goal and task, acceptance criteria, verified file/checkpoint state, evidence references with
versions, decisions and rejected approaches with reasons, uncertainty, and one executable next
action. Keep the complete record outside the active prompt and retrieve narrow source excerpts when
needed. Treat summaries as observations; the current specification, files, source artifacts, and
controller checks remain authoritative. [C-005](claims.jsonl) [C-006](claims.jsonl)

The practical defense is an evidence-preserving failure loop, not a length-only reset rule: freeze a
specific wrong decision, inspect the actual request and evidence versions, determine whether the fact
was absent/stale/conflicting or present but misused, and compare a focused replay with the same
requirements and authoritative evidence. Keep the replay read-only. This is a diagnosis to run on
representative Vanguard cases, not a claim that one successful replay proves the cause. [C-007](claims.jsonl)

## What the linked article establishes

Omid Saffari’s article (2026-10-24) is an AI-assisted secondary engineering synthesis, not a new
experiment. Its strongest contribution is a practical diagnostic sequence and a careful separation
of compaction, retrieval, isolated exploration, prompt ordering, and tool-output shaping. Its stated
caveats match the Chroma report: no universal safe threshold, no identified mechanism, and no
automatic-retriever evaluation in the focused-history comparison. Use its proposed workflow as a
pilot hypothesis, not as production outcome evidence. [C-002](claims.jsonl) [C-003](claims.jsonl) [C-007](claims.jsonl)

## Empirical evidence and its boundaries

- **Position matters in tested long-context tasks.** Liu et al.’s peer-reviewed TACL study varied
  context length and the position of relevant passages in multi-document QA and key-value retrieval.
  Accuracy was often higher when evidence appeared near the beginning or end and lower in the middle.
  The studied models are from 2023-era evaluations; this demonstrates a failure mode, not a universal
  curve for today’s models or agent workflows. [C-001](claims.jsonl)
- **Chroma’s report tests several controlled conditions, not real agent production rate.** Its 2025
  technical report evaluated 18 models across extensions of needle retrieval, distractor and haystack
  structure conditions, LongMemEval, and repeated-word generation. Not all models appeared in every
  experiment. The report says it does not explain the mechanism and is not exhaustive of real-world
  synthesis or multi-step tasks. Its repeated-word condition also grows output length with input
  length, so it is not a pure input-length manipulation. [C-001](claims.jsonl) [C-002](claims.jsonl)
- **The focused LongMemEval comparison tests an oracle-like selection condition.** Chroma filtered
  LongMemEval-S to 306 prompts, with full histories averaging about 113k tokens and manually
  adjusted focused prompts averaging about 300 tokens. The focused condition scored better across
  tested model families, but manual selection used labeled relevant content. It does not show that
  an automatic retriever or summarizer can find every decisive fact. [C-003](claims.jsonl)
- **LongMemEval makes conversational memory multidimensional.** The ICLR 2025 benchmark contains
  500 questions across information extraction, multi-session reasoning, temporal reasoning,
  knowledge updates, and abstention. Its reported full-history versus oracle-evidence differences
  are tied to the benchmark and systems evaluated in 2024; they are not a current Codex or Vanguard
  performance estimate. [C-004](claims.jsonl)

Together these studies reject “the window fits, so all information is equally usable.” They do not
support “more tokens always make a model worse,” “shorter is always better,” or “a fixed fraction of
the window is the rot point.” Retrieval quality and summarization quality require their own checks.

## Operational controls: distinct jobs

1. **Compaction** shrinks active history and keeps a continuation representation. OpenAI’s API
   compaction item can be opaque and has replay/tool-sequencing requirements; Anthropic documents a
   threshold-based API compaction feature. Neither API feature verifies that a task-critical fact
   survived. Codex CLI also describes automatic compaction in its own agent loop. These are API/CLI
   surfaces, not evidence that Vanguard can change the parent Codex Desktop chat. [C-005](claims.jsonl) [C-008](claims.jsonl)
2. **Durable state** preserves the objective, accepted decisions, file and Git state, check results,
   evidence paths, unresolved questions, and next action outside one model window. It lets a fresh
   worker continue without replaying the whole chat, but the controller still has to keep it current
   and compare it with real files/evidence. Vendor reports describe this as useful practice; they
   are not universal controlled comparisons. [C-006](claims.jsonl)
3. **Retrieval** reloads a relevant portion of a source when the current decision needs it. Store
   identifiers and locations rather than loading an entire corpus. Preserve a path to the complete
   source and identify version/date; if the evidence is missing or conflicting, widen the search or
   block instead of treating an incomplete excerpt as truth. [C-005](claims.jsonl)

## Vanguard audit: current behavior and concrete gap

The existing harness already implements useful context boundaries. `messages_for` creates a
task-specific prompt rather than passing the parent Codex Desktop transcript, includes a goal, task,
spec excerpt and up to three recalled project-memory facts, and tells the worker to verify memory
against current files (`src/vanguard/agents.py:305-351`; `src/vanguard/runner.py:427-440`). The
LocalWorker reserves generation/tool space, estimates input size in UTF-8 bytes, caps turns and
sessions, archives prior windows, starts the next context from the original seed plus a compact
handoff, and pauses after repeated no-progress (`src/vanguard/agents.py:384-470`;
`src/vanguard/sessions.py:185-254`). Checkpoints bind task/spec to the same worktree and make
interrupted checks with unknown outcomes stop for inspection (`src/vanguard/sessions.py:46-77,
122-183`). CodexWorker launches an ephemeral task-specific CLI process; that keeps a Vanguard
worker invocation separate from the user's current chat but does not let the controller inspect or
reset the parent Codex Desktop history (`src/vanguard/agents.py:791-826`).

The audit found a direct context-access mismatch: the shared prompt says to call
`read_context(document='spec')`, but that tool is exposed by LocalWorker, while CodexWorker and
HermesWorker receive CLI prompts with different capabilities (`src/vanguard/agents.py:145-159,
305-351, 736-824`). The durable full spec is written to each run's `SPEC.md`
(`src/vanguard/runner.py:343-345`), so the fix is to give each backend a truthful route to that
artifact and stop clearly if access is unavailable. The prepared implementation plan
`9e4763a68925` captures this bounded behavior and a human gate for modifying the worker spec-access
boundary; implementation has not started.

## Concrete policy for future work

- On start/resume, re-read the saved goal, canonical spec, task status, latest checkpoint and current
  files; do not use a chat recap as task state.
- Assemble a fresh per-task packet with the exact current objective/criteria, relevant verified
  facts and their source/version, accepted and rejected decisions with reasons, open uncertainty,
  and a concrete next action. Give each backend a real retrieval route for details. Keep unrelated
  history and full logs out of the active context; retain them on disk for targeted retrieval.
- Label model summaries, retrieved pages and tool output as observations. Current spec and files
  plus controller-run checks decide what is accepted. A memory hint never overrides newer evidence.
- Use hard size/turn budgets for capacity and interruption handling only. Choose quality thresholds
  from measured performance on the deployed model and representative tasks, not from a universal
  percentage or message count.
- When a specific failure occurs, save the decision, model/backend/version if available, required
  facts, evidence revisions and a privacy-safe request-component manifest. Compare the original with
  a focused context that preserves the required evidence, holding the task requirements constant.
  Do not persist hidden reasoning, secrets, or full prompts merely to claim an audit.
- For Codex Desktop's parent chat, the controller can provide durable project checkpoints and
  recommend continuing from them in a fresh client conversation; it cannot guarantee or operate on
  private chat history unless Codex exposes a documented interface for that action.

## Unresolved questions

- Do current Codex and configured local-model routes show the same failures on a frozen Vanguard
  task suite? No live-provider experiment was performed in this study.
- Which task-critical facts and version fields belong in a minimal controller-built context manifest
  without storing private prompt content?
- Do live Codex and Hermes models consistently follow the complete specification delivered on
  stdin? Local adapter fixtures verify transport, but no live-provider compliance check was made.

## Evidence status

The source and claim ledgers were validated with Vanguard's research validator: 11 sources and 8
evidence-linked claims. The verified dispatch contract is implemented on integration branch
`vanguard/dc298ab3979d/integration`: commit `0e95440f` validates the current run identity, plan
revision, and complete published specification before each LocalWorker, Codex, and Hermes dispatch;
`c04c1767` documents the route matrix and links the orchestration skill to this contract. The focused
context-integrity tests passed (32), the full suite passed (456 passed, 3 skipped), and Ruff passed.
These are local controller/adapter checks; they do not establish live-provider behavior or improved
model task quality. The initial documentation worker attempt remains a failed historical event
because that checkout could not write the skill file; controller recovery integrated and verified
the docs, then the saved Vanguard run completed all integration checks with status `complete`.
Recovery and final check evidence are in `.vanguard/runs/a8372c5af632/evidence/`. No live-provider
model-quality evaluation was performed. Provider-backed worker calls were used during implementation:
one Hermes worker attempt and two Codex CLI worker runs. The [Codex CLI usage report](../../.vanguard/runs/a8372c5af632/evidence/usage-report.json)
records two reported model turns and 5,481,721 cumulative input tokens, of which 5,377,920 were
cached; it also records 21,907 output tokens and 6,223 reasoning tokens. These CLI counters include
saved failed attempts and are bookkeeping, not context-quality evidence or a ChatGPT subscription
meter. Hermes usage was not reported. This workspace remains in `review` pending human review of the
synthesis and implementation boundary.
