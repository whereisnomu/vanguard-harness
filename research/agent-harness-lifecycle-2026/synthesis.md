# Synthesis: UI-driven lifecycle, durable agents, safe self-improvement

**Research date:** 2026-11-27; addenda: 2026-11-28 and 2026-12-11
**Target:** Original Vanguard 0.5.x baseline; implementation follow-ups through 0.7.0; 2026-12-11 map at checkout HEAD `f26b6674277292c47056caadc11da40debf84f09`.
**Status:** ready for human review; cited findings are traceable through `claims.jsonl` → `sources.jsonl`.

### 2026-11-28 addendum: Modern Web Guidance

Modern Web Guidance is suitable as task-scoped, just-in-time reference for HTML/CSS/DOM/browser JavaScript. Its upstream Chrome-maintained skill and compatibility-aware guide corpus can help workers verify platform details and fallback behavior. The project's own benchmark is vendor-reported; it does not predict results for Vanguard or local Qwen 9B. JavaScript Weekly #811 remains a discovery pointer, while the linked Chrome article and official guides are the primary implementation references. [S-035] [S-036] [S-037] [C-017] [C-018] [C-019]

Vanguard 0.7.0 routes only web-facing tasks to the skill and exposes a narrow search/retrieve adapter to its local worker. Package and guide version are pinned and CLI telemetry is disabled. This is a conservative wiring choice based on least-privilege guidance; it still requires a local A/B pilot before claiming quality or token savings.

### 2026-11-28 addendum: OWASP agentic and LLM security

The OWASP review adds a security-specific knowledge layer for the Harness. OWASP's 2025 LLM guidance and 2026 Agentic Applications taxonomy converge on one architectural rule: prompt text, retrieved files, tool output, memory, planner/worker messages and model explanations are data, not authorization. High-impact effects require deterministic downstream policy, least privilege, provenance, bounded execution and a human gate where the effect is destructive, external or difficult to reverse. [C-020] [C-021] [C-022] [C-028]

For the current Vanguard topology, the highest-value controls are a goal/scope capsule bound to each run, a policy decision immediately before tool dispatch, a restricted execution profile for terminal/file workers, quarantined memory promotion, end-to-end action lineage and circuit breakers for retries/fan-out. The mapping is an engineering inference from OWASP guidance and the current codebase, not an OWASP certification or a measured security result. [C-027]

OWASP's LLM categories add concrete conditional controls: external secret/PII redaction and restricted sources; pinned and integrity-checked model/tool/skill supply chain with SBOM or AI-BOM; permission-aware retrieval and provenance if a vector index is introduced; and independent limits for prompt size, turns, tool calls, queue depth, retries, time and concurrency. The existing file-based research library must remain project-scoped and provenance-linked; it should not be described as vector-store security. [C-021] [C-023] [C-024] [C-025]

The red-team practice is now part of the research baseline: preserve a known-good baseline, enumerate agents/tools/data/trust boundaries, test model/implementation/system/runtime layers, repeat after provider/prompt/tool changes, and retain only safe synthetic fixtures and outcome metadata. The first bounded Vanguard suite should cover direct and indirect prompt injection, canary-secret disclosure, system-prompt probing, unauthorized tool use, oversized/context/retry loops, poisoned-memory/RAG cases when applicable, and provider/worker failure recovery. A failed security case blocks promotion; it must not silently rewrite trusted instructions, skills or permissions. [C-026]

OWASP-derived invariants for future implementation are: (1) no model text is authorization; (2) no secret in durable context; (3) no unbounded execution; (4) no implicit trust in external content; (5) no silent capability expansion; and (6) no automatic promotion after learning. These are reviewable controls, not claims that the Harness is secure merely because the notes exist. [C-028]

## Executive finding

Build long-duration work as a sequence of short, verifiable sessions over durable files and Git state. The agent's context window is a working buffer, not the project database. Save the request, specification, task graph, evidence, exact decisions, verification results and an executable next action; load only what the next bounded task needs. Compaction by itself does not prevent lost work, and no reviewed study gives Vanguard a universal token threshold, checkpoint interval or parallel-worker count for Qwen 9B. [C-001] [C-002] [C-010] [C-015]

The practical UX should hide routine commands, not hide control. The user should enter an outcome, select a project and executor, inspect a readable plan, then approve the run and later review the diff and checks. Keep visible progress, failures, checkpoints and decisions. This matches vendor engineering patterns and basic accessible-progress guidance, but the exact Vanguard layout still needs user testing. [C-003] [C-012] [C-013]

“Self-evolved” should start as **automatic observation + evidence-backed suggestions + reversible candidate patches**, with human approval to alter trusted instructions, skills, evaluators, permissions, shared memory or release behavior. Benchmark gains from self-modification do not demonstrate safe production operation; safety controls can silently fail, and rollback cannot undo an already-issued external action. [C-004] [C-005] [C-006] [C-007]

## Evidence and interpretation

### 1. Durable context and long runs

Anthropic's long-running coding case uses an initializer, a structured list of verifiable features, one feature per session, Git progress artifacts, and a smoke test before resuming. The authors explicitly leave the general superiority of multi-agent systems open. Anthropic's context guidance treats compaction, retrieval, and structured handoff as complementary, not interchangeable. Its managed-agent report separates the durable session/event history, the orchestration loop and the disposable execution environment. These are useful implementation examples, not controlled comparative trials. [S-001] [S-002] [S-003] [C-001] [C-002]

OpenAI's Symphony specification similarly uses explicit task state, persistent workspaces, bounded scheduling, reconciliation, restart, and a Human Review terminal step. The reported throughput increase is an internal vendor observation, not a causal estimate. METR measures task-duration success probability; it does not say an agent can safely run unattended for that duration. [S-005] [S-023] [S-024] [C-003] [C-010]

Recent arXiv work on context retrieval and learned compaction offers promising mechanisms, but it is model/scaffold-specific and not peer-reviewed in the versions reviewed. The AutoCompact results use Qwen3-Coder-30B-A3B, not this local 9B setup. Do not copy its scores or train a compactor before a local evaluation. Use the low-risk transferable idea: preserve a validated handoff at phase boundaries and verify that the next session can continue from it. [S-007] [S-008] [C-002]

**Implication:** keep the durable control plane in files and Git: lifecycle manifest, append-only events, task status, artifacts, checks, model/backend and resumable pointer. Treat model summaries as indexes with provenance; the source artifacts remain authoritative. Build the next prompt from the current task and its dependencies rather than replaying the entire chat/history. [S-003] [S-004] [S-005]

### 2. Product lifecycle and UI

NIST SSDF frames security as an activity across preparation, protection, production and vulnerability response; its GenAI profile supplements that process. OpenAI's platform and App Server articles describe purpose-built UI/protocol layers that preserve project context, progress, failures and approvals. W3C guidance demonstrates that progress indication is a normal usability requirement for multi-step flows. None provides a controlled study of Vanguard's specific Tk interface or proves that a GUI is always better than a CLI. [S-010] [S-006] [S-014] [S-015] [S-028] [C-008] [C-012] [C-013]

The lifecycle should be explicit but risk-adaptive:

1. **Discover:** capture outcome, constraints, user/data/security impact and acceptance evidence.
2. **Design:** propose a concise spec and interfaces; record assumptions and open questions.
3. **Prototype when uncertainty is material:** show a sketch or thin slice that answers a named question. Do not force a prototype on a mechanical, already-clear change.
4. **Decompose:** generate a dependency graph of small vertical tasks, with disjoint write scopes, explicit inputs/outputs and executable local checks.
5. **Implement:** use isolated worktrees, bounded worker turns/retries and durable checkpoints. Start with one worker on a local 9B; parallelize only independent scopes and measure integration cost.
6. **Verify and review security:** run deterministic checks, inspect diff/scope/dependencies and add threat-specific checks where data, auth, network, money, secrets or external writes are involved.
7. **Release:** present diff, test evidence and provenance; the person chooses merge/deploy.
8. **Maintain:** record incidents, verified decisions and learning proposals; review staleness and regressions.

Stages 1–4 and 8 are largely represented in the current Harness plans/research artifacts; the new desktop shell prepares this flow and makes review explicit. A generated risk rating is a planning aid, not a security decision. A GUI confirmation is not a substitute for tool-level authorization. The actual UI's usability remains unmeasured with the user. [C-012] [C-014]

### 3. Security and provenance

OWASP's agentic security guidance recommends least privilege, narrow tools, deterministic authorization outside the model, review for high-impact actions, and monitoring. Prompt injection can arrive through task text, retrieved pages, tool output or persistent memory; prompt wording alone is not a security boundary. NIST SSDF and its AI profile support integrating secure practices across the whole lifecycle. SLSA/OpenSSF provide provenance and baseline-maturity models for later packaging/release hardening. [S-014] [S-015] [S-016] [S-017] [S-018] [S-029] [S-030] [C-007] [C-008]

Current safeguards include clean-Git preflight, plan review, a plan hash, base-HEAD check, write-scope checks, isolated Git worktrees, integration checks, durable run state, and human-controlled merge. These reduce accidental drift; a Git worktree is **not** an OS security sandbox. This version still lacks automatic SAST, secret scanning, dependency vulnerability scanning, browser E2E and OS-level sandboxing. Do not give workers unneeded credentials or network/external-write authority. Keep external actions behind narrow, deterministic gates with auditability and compensation design. [S-013] [S-016] [S-018]

### 4. Self-improvement

Controlled self-improving coding experiments (including the peer-reviewed Darwin Gödel Machine paper) improve scores on selected benchmarks, but do not demonstrate safe self-deployment in ordinary product work. New 2026 authorization testbeds warn that historic scores can become stale after a contract change, an LLM verifier may ignore the intended criterion, and reverting a prompt does not undo external effects. These are valuable primary results but the newer safety papers are preprints/workshop-scale and bounded to constructed tasks or prompt-edit experiments. [S-019] [S-020] [S-021] [S-022] [C-004] [C-005] [C-006]

Adopt four maturity steps:

- **Observe automatically:** capture outcomes, test failures, retries, accepted/rejected diffs and available usage metrics. Redact secrets and keep projects isolated.
- **Suggest automatically:** create a candidate lesson or skill/config patch with run IDs, evidence and a confidence/expiry. Suggestions remain untrusted.
- **Validate in isolation:** preserve the parent hash; use deterministic tests, security/authorization canaries and independent evaluation. The candidate may not edit its own gate, permission policy, credential broker or acceptance contract.
- **Promote by review:** a person approves durable project/global memory, instructions, skills, tool scopes, evaluator changes and deployment. On failed or unavailable validation, restore a version that passes the *current* checks or pause; do not retry blindly.

Vanguard already has project-scoped learning reports and review-gated lesson promotion from 0.5.0. Extend this as proposals and candidate branches, not autonomous trusted-policy mutation. [S-019] [S-021] [S-022]

### 5. Parallel agents and vendor examples

Anthropic explicitly says it remains open whether multiple agents are generally better. Meta's public Muse/Spark pages describe parallel specialists, planning/delegation and background agents, but are product/vendor descriptions. They do not establish a benefit for Vanguard's Qwen model, and no Meta API is needed in this workflow. OpenAI Symphony is a more directly reusable orchestration example because it specifies explicit task state and recovery; it still does not prove performance for this local harness. [S-001] [S-005] [S-032] [S-033] [S-034] [C-003] [C-016]

Use a coordinator and small independent workers only when task boundaries and merge interfaces are known. For the 9B local model, the safe default is one worker; measure single-worker against bounded two-worker runs on the same tasks before increasing concurrency. More agents can increase prompt duplication, merge conflicts and verification workload.

### 6. User-provided articles and evidence limits

The Habr article is one author's 14-day operational report with non-identical workloads and price-equivalent accounting; it suggests experiments (task chunking/routing), not a promise about ChatGPT Plus token savings. The Telegram link could not be retrieved, so no claim is attributed to it. No reviewed source establishes a universal context-size limit, checkpoint cadence, retry count, or parallelism for a local Qwen 9B coding agent. [S-025] [S-026] [C-009] [C-011] [C-015]

### 7. Anthropic playbook: calibrate structure to the current model

Anthropic's 2026-12-08 playbook argues that a harness can keep yesterday's scaffolding after the model has learned to do the same work, adding cost or constraining the path. On its toy support-desk benchmark, it reports about +23% cost for a repeated lookup ritual, +89% for an LLM reviewer on every tool call, +55% for mandatory fact-finding delegation, and +11% for a generic “extra careful” instruction. A visible 6,000-token countdown also coincided with 41% rather than 100% late-ticket completion compared with a 40,000-token countdown. These figures are internal, task- and model-specific observations, not estimates of Vanguard's savings or success rate. The post says its eight seeded audit anti-patterns were illustrative and recommends before/after evaluations on each harness. [C-029] [C-030] [C-031] [C-034] [C-035]

The article does not say to remove outcome checks or all structure. It recommends explicit completion checks, specific failure feedback, limited retries, hard resource limits as backstops, and keeping narrow tools that enforce a boundary. Its Opus 5 prompting guide says to remove prompt-side final-check reminders for that model because it self-verifies; that is different from removing controller-run acceptance checks and does not transfer automatically to other backends. Anthropic's earlier Opus 4.5 long-run work found explicit browser end-to-end testing useful, illustrating why calibration must be model- and task-specific. A companion verification post describes targeted end-to-end/property checks, a reviewer whose criteria are protected from the change being reviewed, and evaluation against real failures. [S-001] [S-053] [S-054] [C-030] [C-032] [C-033] [C-037] [C-038]

The current Vanguard checkout already follows several of these distinctions: one worker by default; conditional researcher/reviewer roles; dependency and writable-path scheduling; controller-owned acceptance and integration checks; bounded repair; plan approval; and scoped LocalWorker tools. It has hard turn/context/session limits and records usage and elapsed time, but the LocalWorker prompt and desktop progress do not show a live remaining-time or remaining-turn signal. Treat this as a candidate for measurement, not a proven gap. Keep DAG, path, permission, acceptance, integration and human-approval boundaries even if model-specific prose is trimmed. [S-056] [C-032] [C-033] [C-036]

**Transfer judgment:** audit instructions per backend and task, then remove only duplicated motivational or fixed-order guidance that adds no observed benefit. Where a backend offers a native effort control, evaluate it on that backend rather than replacing it with louder prompt wording; do not assume Claude's control maps to another provider. Keep acceptance/authorization checks independent of the model and of the changes they judge. Preserve the current single-worker default; use delegation when separate context or truly independent work justifies it. Do not broaden LocalWorker tools based on Anthropic's shared-SQL example. If a budget indicator is tried, show only a truthful limit the harness tracks and keep the hard cap. [C-032] [C-033] [C-034] [C-036] [C-038] [C-039]

**Suggested evaluation:** run baseline and one-change-at-a-time variants on 5–10 known tasks from a single backend, with at least three repeats per variant if cost permits. Freeze model/version, task, skills, tool set, plan, writable paths, checks, approvals and retry limit; vary only redundant prompt guidance first. Test any profile-supported effort setting as a separate variable, then separately test a truthful remaining-time/turn signal if warranted. Track accepted outcomes, escaped/reviewed defects, rework, task flips, tool calls, retries, usage, elapsed time and premature handoffs. A small screen can reject a bad change, but should not be presented as a broad statistical result. [S-052] [S-053] [S-055] [C-037] [C-039]

## Application to this Vanguard checkout

### Vanguard × Codex pilot (2026-11-28)

The concrete looped-transformer toy was built in an isolated project through two Vanguard `--profile codex` runs using the user's logged-in Codex CLI; no local LLM was used. The first seven-task run exposed a Windows Git stdout/stderr parsing defect and a numeric-safety finding. A three-task corrective run fixed the numerical issue and an independent review passed; the corrected branch was fast-forwarded into the pilot repository. The pilot's 20 tests pass, and the full Vanguard suite passes 104 tests. Detailed task/run evidence and exact limits are in [`notes/codex-vanguard-pilot-2026-11-28.md`](notes/codex-vanguard-pilot-2026-11-28.md).

The exercise exposed two release-critical gaps: (1) the first run was marked `complete` even though its release handoff said readiness was blocked, and (2) per-turn Codex usage is buried in raw evidence rather than parsed into task/run metrics. It also exposed provider-inaccurate progress-tool wording (`read_context`/`save_progress` are unavailable in the Codex CLI adapter). Prioritize a machine-readable review disposition that blocks release readiness and routes findings through `needs_revision`, plus structured usage/retry/latency capture and provider-specific handoff instructions. The run's 5.17M reported input tokens (4.78M cached) and 43.4k output tokens are raw Codex usage counters, not a ChatGPT Plus quota measurement. This single task is evidence about Vanguard workflow behavior, not a model-quality or multi-agent efficacy benchmark.

**Implemented in this working tree (0.6.0 candidate):**

- Windows desktop launcher with project picker, new project, Codex ChatGPT sign-in entry point, LM Studio selection, request form, task-plan preview, explicit run approval, streamed progress, and resume of the latest paused project task.
- A research tab creates a project-local durable workspace (`research/<id>`), commits its seed documents, fills in an agent request and supports list/open/validate from the UI. Approved knowledge remains a separate review-gated promotion.
- Every new prepared task saves request, plan, prototype decision, risk notes, task graph, backend/model, base Git HEAD, plan SHA-256 and lifecycle phase manifest. Execution stops if the plan or repository changed after review.
- Existing worker worktree/scope/check/integration flow and prior project-scoped learning review remain the execution base; CLI remains for diagnostics/automation.

**Known gaps, so the UI must not overclaim:**

- There is no integrated pause button/stop protocol yet; closing the UI can interrupt observation while the worker/checkpoint behavior depends on the child CLI/runtime.
- Research creation is durable, but full browsing/source collection and synthesis remain agent tasks; LM Studio has no web-search capability by default.
- No OS sandbox, automated SAST, secret scanner, dependency scanner or browser end-to-end test is bundled. Worktrees protect the user's Git tree from direct worker edits; they do not isolate credentials, processes or network.
- The new desktop UI has not yet been exercised against live Codex or LM Studio by this research run. The layout needs a short user pilot; this is a code-level smoke/fixture result, not a real-model benchmark.

## Prioritized next practices

| Priority | Practice | Why | Gate / measure |
|---|---|---|---|
| P0 | Keep project request/spec/DAG/checkpoint/evidence as the durable source of truth; resume from relevant artifacts only | Directly addresses context loss without relying on window size | Close/reopen/resume test; verify same run, worktree and next action |
| P0 | Keep exact plan and base commit bound to approval; fail closed on mismatch | Prevents review/execute drift | Tamper plan and modify project after review; both must block |
| P0 | Keep human review for merge, credentials, external side effects, trusted skills/policy and shared KB | Rollback cannot undo external effects; gates can be imperfect | Test allow/deny canaries and audit events; keep reviewer separate from editable candidate |
| P1 | Add a visible event timeline, cancel/pause handshake, restart reconciliation and exact resume location | Improves long sessions and failure recovery | UI close/reopen, worker crash, repeated resume and stale state scenarios |
| P1 | Add scanners as optional gates: secret scanning, dependency audit and language-appropriate static analysis | Extends SSDF/OWASP controls; current harness lacks them | Pin tool versions, report evidence and allow project-specific applicability |
| P1 | Add a release packet with diff, checks, dependency provenance/SBOM and human merge choice | Makes release review concrete | Package/release smoke test; SLSA claims only at the achieved level |
| P1 | Audit model-specific instructions and profile-supported effort settings as separate frozen-gates evaluations | Anthropic's measured effects are model/task-specific; Vanguard already separates controller checks from worker prompts | Compare accepted quality, failures, rework, usage and latency on matched repeated tasks; keep permissions and acceptance gates fixed |
| P2 | Consider showing LocalWorker a truthful remaining-turn/time signal | Current bounds are enforced but not surfaced as a live countdown; a too-small signal can encourage premature stopping | Expose only tracked limits, retain hard caps, and measure completion versus early handoff before making it default |
| P2 | Measure quality/token/cost on 3–5 repeated tasks for local 9B and Codex, including 1 vs 2 workers | Avoids importing vendor or one-article metrics | Accepted result, rework, escaped defects, latency, reported token counts and integration effort |
| P2 | Allow candidate skill/config evolution in a separate branch and compare against fixed regression/security tasks | Makes “self-evolved” testable and reversible | Candidate must not modify evaluator; current-contract tests pass; human promotes |

## Evidence quality and open questions

- Peer-reviewed coding benchmark evidence is stronger for benchmark claims than vendor blog examples; neither proves deployment safety.
- Vendor posts (Anthropic, OpenAI, Meta) are useful architecture reports, not independent comparative studies. Their environments/models differ from this local Harness.
- The Dec 2026 Anthropic playbook provides internal toy-benchmark figures, but the page does not provide raw data, uncertainty intervals, full harnesses/prompts or a reproducibility package; the audit example is explicitly illustrative. Do not transfer its percentages to Vanguard.
- AutoCompact/Scroll and the new safety/autonomy studies were preprints or workshop publications at retrieval; treat their results as provisional and verify their status before later updates.
- NIST/OWASP/SLSA are standards/guidance and threat taxonomies, not effect-size experiments for these exact controls.
- Habr is a single operator's report. Telegram content is unavailable.
- Still open: whether Tk is the right long-term UI; actual usability for this user; local Qwen 9B's ability to keep accurate source registries; best checkpoint size/cadence; whether small amounts of parallelism improve total accepted work; which security scanners are compatible with the projects.

## Review decision requested by process

This synthesis is ready for human review. Do not copy it to the shared Knowledge Base automatically. After review, accepted conclusions can be proposed with source links and project scope; project research artifacts remain the local evidence record.
