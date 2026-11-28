# Research charter

## Primary question

Какая архитектура typed decision / System One моделей — Jev и альтернативы — оптимальна для принятия решений в Vanguard по качеству, задержке, стоимости, контролируемости и риску?

## Scope and exclusions

- Scope: typed decision/System One models that consume a text state plus declared questions/options and return structured choices, scores, or abstentions; compare Jev, credible hosted and open-weight alternatives, conventional LLM structured-output baselines, and deterministic rules/classifiers for agent control loops in Vanguard.
- Scope includes: contract/schema behavior, accuracy and calibration, abstention/escalation, latency, cost, privacy/deployment, reproducibility, operational failure modes, prompt/state sensitivity, and how the decision layer should be bounded by deterministic policy and human approval.
- Exclusions: generic chatbot model rankings, unsupported vendor hype, consumer productivity use, autonomous high-impact decisions, credentials/provisioning, and release or procurement decisions outside a bounded engineering recommendation.

## Subquestions and observable outputs

1. What does Jev actually provide, and which guarantees are documented versus inferred? Output: a fact sheet with API contract, operating model, pricing/latency claims, and evidence limits.
2. Which alternatives are credible for Vanguard? Output: a shortlist covering hosted closed models, open/self-hosted decision models, ordinary LLM structured output, and non-ML rules/classifiers.
3. What do independent evaluations show? Output: an evidence table for accuracy, calibration, abstention, adversarial/state sensitivity, and long-horizon limits, with benchmark scope and model versions.
4. What architecture minimizes expected cost and risk? Output: a decision policy with deterministic gates, confidence/abstention thresholds, escalation to a stronger reasoner or human, observability, and a local benchmark plan.

## Completion criteria

- Each substantive conclusion is linked to one or more source records and a specific locator.
- Contradictory or missing evidence and unresolved questions are made explicit.
- A reviewer can trace the synthesis back through claims to sources.
- Every recommended option has explicit strengths, failure modes, operational prerequisites, and a reason it is or is not selected.
- The final recommendation separates facts from inference and includes a reversible pilot with pass/fail metrics rather than assuming benchmark transfer.

## Research owner and start date

- Owner: user
- Started: 2026-11-28T10:21:47.339286+00:00
