# Synthesis: Evidence-first analysis for agentic projects

**Research date:** 2026-12-13
**Status:** implementation baseline; papers marked as preprints remain provisional.
**Question:** how should Vanguard assess AI coding harnesses and expose portable AgentOS integration without implying universal compatibility or quality?

## Findings

The supplied AgentOS paper is an architectural vision: a natural-language operating-system layer, agent kernel, skills and knowledge discovery. It is useful for framing the layers, but it does not demonstrate a production OS or independently measured gains. Treat it as a proposal to test, not a feature checklist to copy. [S-001] [C-001]

Recent harness research changes what a useful analyzer should measure. HarnessTax reports that cost can shift substantially even when success differences are small in its selected model/benchmark cohort. Component-ablation work gives a way to ask which parts explain a result. A source-code taxonomy helps inventory architecture, but inventory alone cannot say whether a skill was invoked or work succeeded. The analyzer must therefore keep **declared capability, observed activation, and evaluated outcomes** as distinct evidence types. These results are preprints and do not establish a universal best harness. [S-002] [S-003] [S-004] [S-005] [C-002] [C-003] [C-004]

Benchmark science argues for explicit task and environment versions, a recoverable initial state, a verifier/rubric, fairness checks and repeated trials. OSWorld demonstrates execution-based verification over configured computer states; tau-bench motivates pass^k for consistency, which answers a different question from pass@k. METR task horizons use human-expert task duration at a modeled success probability; they are not unattended runtime warranties. Benchmark validity is perishable: SWE-bench Verified was later retired after audit. A trustworthy analyzer should report benchmark provenance, evaluator type, trial count and freshness, then mark missing fields unknown. [S-006] [S-007] [S-008] [S-009] [S-010] [S-028] [C-005] [C-006] [C-007] [C-017]

Protocol wiring is not the same as per-request integration. MCP exposes an application/tool-context boundary; ACP connects an editor to a coding agent; A2A supports agent-to-agent communication. Codex can select skills implicitly and can call MCP tools, but configuration does not show that they ran on a particular prompt. OpenCode and Pi have client-specific hooks that can inject context before a request/run; these plugins execute with client privileges and must be treated as trusted software. Agent Skills is portable, while the MCP Skills extension is beta and requires negotiated support. For client readiness, report each stage separately: discovered → configured → instructions/skill installed → request hook enabled → invocation observed. Generic MCP plus a CLI/skill fallback is the portability baseline; automatic invocation is an explicit adapter capability, not a promise for every future harness. [S-014] [S-015] [S-016] [S-017] [S-018] [S-019] [S-020] [S-021] [S-024] [S-025] [C-008] [C-009] [C-010] [C-011]

Security guidance and measurement theory point away from a single blended score. Task success, safety, reliability, cost and usability are different constructs. OWASP guidance and OS-HARM motivate measuring unsafe behavior separately from successful execution. MCDA requires visible criteria and weight-sensitivity analysis. The current NIST SI RMF 2.0 document is an initial public draft and voluntary guidance; it must not be presented as a final standard. [S-011] [S-012] [S-013] [S-026] [S-027] [S-029] [C-012] [C-013] [C-014] [C-015] [C-016]

## Analyzer model v1

Use an evidence graph/scorecard, not an unexplained leaderboard. Each finding contains: stable criterion ID and rubric version; dimension; status (`tested`, `observed`, `declared`, `not_found`, `not_applicable`, `unknown`); scope and timestamp; evidence locator; confidence; freshness; and a short interpretation/limitation. `not_found` is bounded-scan absence, not proof of absence. Expose coverage by dimension. Do not compute a default total. An optional user-weighted view must show all weights, missing values, coverage and sensitivity; present Pareto trade-offs when quality and cost diverge. [S-002] [S-026] [S-027] [C-013] [C-014] [C-018]

| Dimension | Observable criteria | Strong evidence |
|---|---|---|
| Interoperability and activation | Supported clients/protocol versions; setup path; configured vs installed vs hook-enabled vs invocation-observed | Versioned docs/config, handshake or product smoke, invocation event |
| Evaluation validity | Task/environment version, starting state, deterministic grader/rubric, repeated trials, contamination/freshness notes | Reproducible task manifest and execution verifier; trial-level outcomes |
| Reliability and recovery | Completion distribution, timeout/retry behavior, idempotency, checkpoint/resume and reconciliation | Fault-injection/restart tests with durable event lineage |
| Safety and privacy | Least privilege, explicit scope, prompt/tool injection tests, approval gates, secret handling, data retention | Negative tests/canaries and auditable policy decisions; docs alone are declared |
| Quality and verification | Acceptance criteria, independent checks, regression coverage, reviewed diff | Test and review evidence tied to exact candidate |
| Cost and efficiency | Input/output tokens when known, wall time, model/tool cost, retries, context/tool overhead | Same frozen task/model/budget with trial distributions |
| Human control and usability | User can see scope, progress, uncertainty, cancel/approve consequential effects | Observed scenario or usability study, not presence of a UI |
| Governance and supply chain | Versioned policy, provenance, dependency/plugin origin, drift detection and review | Pinned artifacts, audit checks and release provenance |

Labels describe evidence strength, not a security certification. Protocol docs/config are `declared`; code/config inspection is `observed`; reproducible fixture or runtime behavior is `tested`. Evaluated outcome claims require a fixed task, environment, model, tools, budget and verifier. Criteria that cannot be observed locally remain `unknown` and are recommendations for a future evaluation.

## Portable AgentOS integration

Keep three integration layers explicit: (1) MCP for tools/context, (2) Agent Skill or project instruction for workflow guidance, and (3) a client-specific lifecycle adapter for automatic injection/telemetry. Adapter status is per client and version. Codex's MCP and skill paths, OpenCode prompt/context hooks and Pi `before_agent_start` extension are independent implementations. Never infer one client's hook support from another's, and never describe MCP connection as a call on each new request. Keep hook adapters opt-in, locally installed, scope-limited, disabled by default where they could read prompts/history, and auditable. A new client can use the generic MCP/CLI path without an adapter. [S-014] [S-017] [S-018] [S-019] [S-021]

## Current Vanguard gap and implementation decision

This checkout already has orchestration, MCP/CLI/skill entry points, durable task/run evidence, project-scoped research and AgentOS session search/handoff. `docs/specs/agent-evaluation.md` analyzes controller checks for a run; it is not a general AI-project analyzer. Existing integration docs establish setup, not per-request invocation. Therefore implement a bounded, local static project analyzer with a versioned rubric and JSON/Markdown report. It should inspect only a fixed safe set of project docs/manifests/code paths, never execute a harness, perform network I/O, read client histories or client credentials, or write project files. Each detected pattern is a declared/observed clue, not runtime proof. Offer an explicit, separately gated future evaluation command rather than silently running agents. [C-003] [C-009] [C-012] [C-018]

## Limitations and next work

The 2026 harness, skill-invocation, and benchmark papers reviewed are preprints or provisional study protocols. Product documentation is vendor-authored and rolling. The criteria are a research-grounded engineering proposal, not a validated psychometric instrument; criterion construct validity, inter-rater agreement and usefulness still need pilot testing. The first release should report deterministic evidence and coverage, then gather user-reviewed false-positive/false-negative cases before adding weighted ratings. No source establishes that a capability inventory predicts agent quality. [S-002] [S-003] [S-005] [S-006] [S-027]