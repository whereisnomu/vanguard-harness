# Runtime audit — 1 December 2026

Scope: read-only inspection of the current working tree, including existing uncommitted changes. No models, workers, Git mutations or test suite were run. These are code observations and engineering recommendations, not measured performance results. Historical failed jobs do not establish current defects.

## 1. Measure accepted outcomes before adding routing intelligence

**Implemented:** profiles, explicit backend selection and role routes. `src/vanguard/profiles.py:9` resolves a named/configured profile; `src/vanguard/cli.py:417` assigns configured implementer/reviewer/researcher routes, otherwise the selected profile. Saved routes persist across resume. `src/vanguard/cli.py:92` reports observed usage; `src/vanguard/learning.py:106` aggregates run statuses, task failures and context rollovers. There is also a focused browser benchmark (`tools/benchmark-fast-browser.py`).

**Gap in these interfaces:** these counters do not form a comparable workload scorecard for independently accepted results, human correction time, end-to-end latency and resource consumption. Current routing is configuration-driven, not a measured task-class policy. Calling it “no routing” or “no evaluation” would be incorrect.

**Recommendation:** begin with 12–20 fixed representative tasks (bug repair, feature, UI interaction, application configuration), exact baseline revisions and independent outcome checks. Report accepted tasks / attempted tasks, time to accepted result, human interventions, p50/p95 latency, observed usage coverage and resource consumption. Compare one worker and alternative profiles on the same fixtures before choosing defaults or adding a learned router. Monetary cost stays unknown where billing evidence is absent. Proposed pilot acceptance: a change is promoted only if independent outcome acceptance does not regress and time/usage improves against its recorded baseline; choose numerical thresholds after collecting that baseline.

## 2. Context control and recovery differ substantially by backend

**Implemented:** `LocalWorker` has durable `Session`, pending actions, saved file observations, conservative context bounds and rollovers (`src/vanguard/agents.py:325`, `src/vanguard/agents.py:349`, `src/vanguard/agents.py:379`); `src/vanguard/sessions.py:180` detects repeated stagnation across context windows. This is stronger than a disposable chat transcript.

**Partial:** the local context estimate uses serialized UTF-8 bytes against a token-derived allowance, deliberately conservatively (`src/vanguard/agents.py:349`). Hermes is an opaque oneshot subprocess with 24 turns (`src/vanguard/agents.py:596`); Codex runs ephemeral JSON mode (`src/vanguard/agents.py:657`). Their internals do not share the local per-tool checkpoint contract. `src/vanguard/runner.py:276` continues paused/running work in the same attempt only when its saved checkpoint exists; otherwise interrupted running work becomes failed for inspected retry.

**Recommendation:** expose a capability matrix per backend: actual resumable session support, token estimation method, usage coverage, tool event coverage and cancellation behavior. Add compact semantic handoffs with criterion status, changed artifacts, last verified revision and next action for opaque workers; never label a fresh CLI execution as native session resume. Measure repeat file reads, input bytes/tokens, completion rate after interruption and lost work after forced termination. Use model-specific token counting only if a relevant local-model benchmark shows the conservative estimate is a bottleneck.

## 3. Budget enforcement exists, but whole-run guarantees are incomplete

**Implemented:** optional dispatch envelopes and retry limits; `src/vanguard/runner.py:346` checks attempt budgets, while `src/vanguard/dispatch_evidence.py:136` gates billable dispatch based on observed per-task spend. `docs/CONTROL-PLANE.md:114` explicitly documents the semantics.

**Partial:** check timeout is per check, local worker timeout is per HTTP request, CLI timeout is per subprocess. Neither is a whole-run deadline (`docs/CONTROL-PLANE.md:116`). Cost checks use observed amounts, a call can exceed the remaining allowance, and opaque subprocess calls can contain multiple model calls (`docs/CONTROL-PLANE.md:123`). Unknown spend remains unknown. Optional dispatch activation is `VANGUARD_CONTROL_PLANE=1` (`src/vanguard/control_plane.py:563`); there is no basis to claim it is always enabled.

**Recommendation:** add an explicitly scoped run wall-clock budget and task-class escalation policy, including bounded queue wait, cancellation grace and preserved handoff. For opaque providers, present a time/turn cap and uncertain monetary spend honestly. Pilot acceptance: an intentionally looping synthetic worker stops within the configured deadline plus cancellation grace, preserves enough state for inspected continuation, and never reports missing usage as zero.

## 4. Verification is rigorous; profile repeated verification overhead

**Implemented:** the controller reruns task checks against a fingerprinted candidate before commit (`src/vanguard/runner.py:438`), reruns current and previously merged tasks during integration (`src/vanguard/runner.py:472`), and runs final integration checks (`src/vanguard/runner.py:599`). `src/vanguard/evaluation.py:29` hashes tracked/nonignored untracked file content; `src/vanguard/evaluation.py:132` fingerprints before each observed operation and after stable checks. This protects the identity of what was actually checked.

**Potential overhead, not a measured regression:** with N tasks and one distinct check per task, integration reruns alone grow as N(N+1)/2 checks. Revision fingerprinting traverses repository content repeatedly. Large repos or broad test commands can therefore spend substantial time outside model calls; actual impact has not been measured here.

**Recommendation:** first split recorded time into worker/model, task checks, integration checks, Git and fingerprinting, using fixed workloads. If significant, deduplicate identical argv checks within one immutable candidate revision and introduce explicit cheap/per-task versus full/final suites with dependency-aware invalidation. Do not reuse a passing check across changed revisions without a justified dependency contract. Acceptance: the optimized path detects a synthetic cross-task regression and mutation during checks, while reducing measured controller/check time on the same DAG.

## 5. Clean-tree requirement blocks useful read-only work

**Implemented safety constraint:** `src/vanguard/launcher.py:47` rejects any dirty project before preparing a request (`:54`); `src/vanguard/runner.py:255` does the same at execution, including resume. It deliberately does not stash, commit or reset user edits. The parent’s attempted preparation for this audit returned `Project must be clean; save existing user changes before starting` on the existing working tree.

**Gap:** read-only investigation and planning have different mutation needs from software integration, but the normal preparation entry point applies the same clean-tree prerequisite. This interrupts exactly the common workflow “inspect my current uncommitted work”. Existing dedicated research APIs remain an alternative; this is not evidence that all Vanguard research is blocked.

**Recommendation:** add explicit read-only research/planning mode with a recorded HEAD and working-tree fingerprint, no Git mutations, and an explanation of whether observations include uncommitted files. For write workflows, design an explicit isolated snapshot mode separately; do not silently stash or commit user work. Acceptance: read-only audit preparation succeeds on a dirty fixture, detects a snapshot change, leaves the original HEAD/index/files untouched, and normal integration retains its current clean-tree guarantees.

## Priority

1. Establish an outcome/latency/usage baseline and read-only planning route.
2. Make backend capabilities and whole-run budget semantics explicit.
3. Profile controller/check overhead and context repetition; optimize the observed bottleneck.
4. Evaluate role-specific profiles and concurrency only against independently accepted outcomes.

This audit provides no evidence that simply increasing agents, adding a vector database, or choosing a larger model improves Vanguard’s current workloads.
