# Research charter

## Primary question

Which current, evidence-backed methods can Vanguard use to analyze AI coding harnesses and agentic software projects in a reproducible way, and what analyzer plus portable AgentOS compatibility design should be implemented across Codex, OpenCode, Pi, MCP and future harnesses?

## Scope and exclusions

- Scope: coding harnesses and adjacent agent runtimes; per-client integration and MCP/CLI interoperability; project lifecycle, durable memory, verification/evaluation, reliability/recovery, security/privacy, observability/economics, and human control; measurement ideas from software engineering, reliability engineering, decision science, human factors, and safety assurance.
- Build target: a local, read-only-by-default Vanguard AI Analyzer that inventories declared and observed capabilities, links every finding to project evidence or an authoritative source, reports uncertainty and coverage, and produces machine-readable JSON plus a readable summary. Any runtime probe, external request, client config write, or session-content read must be explicit and separately gated.
- Compare Codex, OpenCode, Pi and generic MCP/CLI clients as integration targets; include other harnesses only when primary artifacts or reproducible evaluations support comparison. Treat product docs as capability declarations, not proof of quality.
- Deliver: (1) source and claim ledger; (2) versioned capability and metric model; (3) bounded local CLI analyzer with fixtures/tests; (4) portable integration contract and setup/check flow for known clients plus a clear generic path; (5) gap map and reproducible acceptance report.
- Exclusions: a single unqualified leaderboard; vendor/benchmark claims treated as universal; model quality ranking without matched tasks and settings; automatic client configuration, network telemetry, project-history upload, secret collection, unrestricted execution, or self-modification of trusted rules; claims that all future harnesses are automatically integrated.

## Measurement principles

1. Keep capability presence, operational behavior, outcome quality, safety, and cost as separate dimensions.
2. Each criterion reports status (tested, observed, declared, not_found, not_applicable, or unknown), evidence locator, freshness, confidence, and scope. Absence of evidence is not evidence of absence.
3. Do not average incompatible dimensions into one default score. Any user-weighted summary must disclose weights, coverage, missing values, and uncertainty; show Pareto trade-offs where relevant.
4. Distinguish tool/runtime effects from model/task effects. Comparative claims require frozen tasks, common graders, repeated trials where feasible, and recorded versions/settings.
5. Prefer deterministic local evidence and safe fixtures. Runtime evaluations are opt-in, bounded, and do not silently change project or client state.

## Completion criteria

- Each material research claim is atomic and traceable to a source ID plus exact section/page/table/figure or repository path and version.
- Search strategy, inclusion/exclusion, access date, source status, contradictions, and unresolved questions are recorded.
- The rubric is actionable: each criterion specifies observable evidence, interpretation, limits, and an implementation/enforcement point.
- The analyzer has a stable versioned schema, deterministic fixture output, read-only default behavior, and tests for missing, stale, conflicting, and unsafe evidence.
- The analyzer's output states scope and limitations; no finding implies security certification or absolute harness quality.
- A user can connect a supported client, verify the integration, locate earlier sessions under explicit scope, and continue a task via a portable plan without assuming invisible per-request integration.
- The final implementation has reviewed diffs, full relevant checks, a release note, and a durable next-step handoff.

## Subquestions and outputs

1. Harness and protocol landscape: What are the real integration points and limits across Codex, OpenCode, Pi, MCP, ACP/A2A and selected runtimes? Output: capability/protocol matrix with compatibility evidence and version dates.
2. Agent evaluation science: What do software-agent, computer-use, web, tool-use and long-horizon benchmarks measure; how do reliability, contamination, task selection and grader validity affect interpretation? Output: validity-aware evaluation guide and local benchmark recommendations.
3. Cross-disciplinary measurement: Which ideas from measurement theory, reliability engineering, MCDA, human factors, and safety assurance improve a project analyzer? Output: justified score/status semantics and uncertainty handling, not decorative metrics.
4. Trust, privacy and governance: What do current standards and primary guidance require for least privilege, prompt/tool injection, provenance, data handling, supply chain, human review and audit? Output: evidence-to-control matrix and residual risks.
5. Current Vanguard gap: Which capabilities already exist, are only declared, or are unmeasured? Output: evidence map against current code/docs and a ranked gap list.
6. Implementation and evaluation: What is the smallest useful analyzer and portable AgentOS contract, how should it be tested, and what remains a future experiment? Output: spec, CLI/report schema, fixtures, acceptance plan, release and follow-up question.

## Research owner and start date

- Owner: user
- Started: 2026-12-13
