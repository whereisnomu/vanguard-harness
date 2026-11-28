# Vanguard × Codex pilot record

**Date:** 2026-11-28 (Europe/Moscow)  
**Purpose:** Exercise the Vanguard task-splitting, isolated-worktree, TDD, review and durable-run workflow on a concrete model-architecture request.  
**Model route:** Vanguard `--profile codex`, using the user's logged-in Codex CLI / ChatGPT account. No LM Studio or local model was used.  
**Limit:** This is one engineering pilot, not a comparative benchmark of models or agent orchestration.

## Request interpretation

The phrase “high extension loop transformer” is not an established architecture name in the supplied request. The pilot treated it as a request for an educational, deterministic toy of a **weight-shared recurrent/looped Transformer block**. It explicitly does not claim to implement GPT, train a model, or reproduce ChatGPT internals. The exact term should be clarified before treating this as a research-grade model specification.

## Run record

- New isolated project: `C:/Users/admin/Desktop/projects/looped-transformer-pilot`.
- Initial Vanguard run `dc1281625a7d`: seven bounded tasks covering source/contract, block, recurrence, CLI, documentation and release review; integration used Vanguard's Git worktree flow. Codex had to be resumed after the Windows sandbox service could not provision its default sandbox. Configuring the supported MXC sandbox made the CLI run work without disabling sandboxing.
- Corrective run `b2a49a4b8d78`: three tasks (numeric guards/tests, contract and handoff update, independent final review) on the first run's integration branch. The reviewed branch was fast-forwarded into the pilot's `main` only after the release checks passed.
- The task graph, worker evidence, run state and intermediate integration worktrees remain under the pilot's `.vanguard/` directory.

## What the pilot demonstrated

- The work was decomposed into reviewable task slices and assembled through Git; context did not need to contain the entire previous run because the request, plan, worker artifacts, review findings and state were persisted on disk.
- A first independent release review found that finite input values could overflow and that an unbounded depth could yield non-finite values / invalid JSON. That finding was retained as an artifact, routed into a separate corrective Vanguard run, addressed test-first, and independently rechecked.
- The final toy uses one shared 28-parameter block across 0–128 passes, reports 28 shared versus `28 × depth` structurally untied parameters, and rejects invalid depth / numerical overflow. All 20 tests pass under the existing Python 3.11.18 interpreter.

## Harness defects exposed and status

1. **Git stderr contaminated machine-readable filenames.** On Windows, harmless LF-to-CRLF warnings were combined with `git diff --name-only -z` output and misread as an out-of-scope path. `vanguard.process.git()` now parses stdout separately and includes stderr only in error reporting. A regression test covers the case; the Harness test suite passes.
2. **Review disposition is not a run gate.** The first pilot's handoff explicitly said release readiness was blocked, yet the Vanguard run state reached `complete`. A later corrective run resolved the finding, but task/run completion must not be treated as release approval. The orchestrator still needs a machine-readable reviewer disposition and a `needs_revision`/`blocked` state that prevents a release-ready result until the required checks and review pass. The handoff prose is not a durable gate.
3. **Codex usage is present in raw evidence, not structured run metrics.** Across the 15 Codex evidence files there are 15 `turn.completed` usage records: 5,171,615 reported input tokens (4,780,800 cached) and 43,358 output tokens. These are raw cumulative Codex counters across tasks/retries; they are **not** a ChatGPT Plus quota or billing calculation. Vanguard should parse usage, retries, elapsed time and outcome per task/attempt so routes and chunk sizes can be compared honestly.
4. **Provider-neutral progress instructions do not guarantee provider tools.** Vanguard's general agent instructions mention `read_context` and `save_progress`; those names are not exposed as Codex CLI tools. For Codex, the repository plan/state/evidence must be the explicit persistence contract, and worker prompts should not ask for unavailable tools.
5. **Windows sandbox selection needs to be explicit and tested.** Default sandbox provisioning failed in this environment; Codex's supported MXC mode worked. Vanguard now passes the configured sandbox mode on Windows while retaining workspace-write boundaries. This was a local environment result, not proof MXC exists on every Windows installation.

## Verification

- Pilot: `python -m unittest discover -s tests -q` — **20 passed**.
- Pilot CLI at depth 128 — exit 0, 129 snapshots, 516 finite coordinates, 28 shared / 3,584 structurally untied parameters.
- Pilot CLI at depth 200 — expected exit 2, clean diagnostic, no traceback or JSON output.
- Harness: `.venv/Scripts/python.exe -m pytest -q` — **104 passed**.
- Codex CLI route was confirmed by Vanguard `runtime.json` as backend `codex`; the local-model route was not used.

## Decision

Keep this pilot as a reproducible orchestration example, not as proof that parallel agents improve quality or reduce subscription usage. Prioritize the machine-readable review gate and structured usage ingestion before calling the harness production-ready for unattended long-running release work. Preserve human approval for merge, trusted skill/memory promotion, credentials and external side effects.
