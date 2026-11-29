# Research charter

## Primary question

Что в конце 2026 года и с горизонтом 2027 должен иметь уважающий себя AI-инженер сверх обычного agent harness, чтобы проектная разработка была стандартизированной, безопасной, практичной и экономичной? Как сопоставить capability map с текущим Vanguard, что внедрять сначала, а что не строить пока?

## Scope and exclusions

- Scope: the smallest credible operating model for AI-assisted software engineering at the end
  of 2026, plus scenarios and preparation priorities for 2027. Examine capabilities above a
  basic agent harness: goal/spec contracts and traceability; evaluation and release gates;
  security, identity, permissions and software/AI supply chain; provenance and project knowledge;
  durable execution, recovery and human gates; observability, SLOs and incident response;
  model/provider routing, latency and unit economics; data/privacy/governance; and team/portfolio
  workflows. Map each capability to a controller, worker, repository, platform or human gate,
  and compare it with the current Vanguard checkout and its existing research workspaces.
- Deliverables: a capability map; evidence-backed must-have-now / 2026 / 2027 / do-not-build-yet
  classification; a Vanguard gap map; a prioritized, reversible roadmap; and a compact pilot
  scorecard with quality, safety, reliability, latency and cost metrics.
- Exclusions: model-weight training and frontier-model ranking; vendor marketing as proof of
  universal productivity; autonomous production deployment or policy mutation; hidden reasoning
  capture; procurement or paid subscriptions; and predictions stated as facts. The 2027 section
  must be framed as scenarios, leading indicators and preparation options, not certainty.

## Completion criteria

- Each substantive conclusion is linked to one or more source records and a specific locator.
- Contradictory or missing evidence and unresolved questions are made explicit.
- A reviewer can trace the synthesis back through claims to sources.
- Each recommendation states its enforcement point, expected benefit, failure mode, rollout cost,
  rollback path and a measurable acceptance criterion.
- Claims about current practices and standards are separated from our engineering inferences and
  2027 scenarios.

## Subquestions and observable outputs

1. **Quality and standardization:** Which artifacts and gates make AI-assisted work repeatable
   (goal/spec, evals, tests, provenance, release criteria)? Output: capability contract and
   mapping to Vanguard.
2. **Safety and trust boundaries:** Which current standards and primary guidance cover prompt/tool
   misuse, identity, least privilege, supply chain, privacy, secrets and human approval? Output:
   threat-to-control matrix with explicit residual risks.
3. **Durability and operations:** What is needed for long-running work beyond checkpoints:
   idempotency, recovery, observability, SLOs, incident handling, backups and human escalation?
   Output: lifecycle state model and operational baseline.
4. **Economics and platform:** How should model routing, caching, context budgets, batching,
   local/hosted fallback, data locality and unit-cost accounting be designed? Output: cost model,
   routing policy and pilot metrics without assuming a vendor winner.
5. **2027 readiness:** Which developments are plausible enough to prepare for, and which are hype
   or premature? Output: scenarios, leading indicators, reversible options and a ranked roadmap.

## Research owner and start date

- Owner: user
- Started: 2026-11-29T06:14:11.326833+00:00
