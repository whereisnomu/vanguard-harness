# Synthesis: typed decision / System One models for Vanguard

Дата синтеза: 2026-11-28. Это research recommendation, а не разрешение на подключение внешнего провайдера или изменение production-поведения.

## Короткий ответ

У Vanguard не должен появиться один «главный AI, который принимает решения». Оптимальная и наиболее эффективная схема — provider-neutral decision adapter поверх четырёх слоёв:

1. deterministic preconditions: свежесть и происхождение состояния, допустимые действия, scope, лимиты и запреты;
2. bounded judgment: Jev или совместимая typed decision модель отвечает на маленькие атомарные вопросы;
3. deterministic policy: код превращает вероятности в `act`, `review_required`, `fallback` или `unavailable`;
4. escalation: более сильная reasoning-модель или человек разбирает низкую уверенность, stale/сложное состояние и любой high-impact side effect.

Jev — хороший кандидат для пилота на низкорисковых текстовых маршрутизациях: у него компактный typed-контракт, быстрый и дешёвый hosted путь, распределение вероятностей и confidence. Но он не заменяет policy-layer: в публичном контракте нет отдельного `abstain`, а независимые исследования показывают чувствительность к формулировке, порядку вариантов, stale state и задачам, требующим промежуточных шагов. `confidence` не является доказательством свежести входа или корректности действия. [C-001] [C-004] [C-010] [C-015]

## Что считать «оптимально»

Стартовые веса для Vanguard: качество и calibration — 30%; containment/abstention — 25%; latency — 15%; total cost — 10%; privacy/deployment — 10%; lock-in/operability — 10%. Это явная гипотеза для выбора, не объективный рейтинг рынка. Safety floor имеет приоритет над score: схема должна валидироваться, ошибка/timeout должны быть отдельным состоянием, retries — bounded, результат — аудируемым, а high-impact или ambiguous действие — эскалируемым. [C-014] [C-015] [C-016]

## Сравнение вариантов

| Вариант | Где силён | Главный риск/ограничение | Роль в Vanguard |
|---|---|---|---|
| Jev 1.14, hosted | Typed `noul`/`choice`/`score`, confidence/probabilities, быстрый и дешёвый text hot path; версия и контракт хорошо описаны. [C-001] [C-002] | Closed hosted service; US processing/retention review; нет native abstain; mutable aliases и drift; vendor evals не заменяют workload eval. [C-019] [C-020] [C-021] | Кандидат A для контролируемого low-risk pilot при разрешённых данных и pinned model ID. |
| Cloudflare Clef-flash / Clef | Open weights, typed decision contract, zero-data-retention claim; flash дешевле и меньше, Clef имеет больший context; multimodal variants. [C-006] [C-018] | Hosted terms, context/price/version change; self-hosting требует отдельного ops; benchmark claims provider-specific. | Кандидат B: параллельный hosted/open-weight pilot, особенно если нужен Cloudflare perimeter or modality. |
| Strands Decider v2 E2B | Local CLI/HTTP serving, open workflow, explicit device choice, typed questions and local data path; project reports a roughly 2.3B-effective-parameter E2B target for a 24 GB GPU. [C-007] | Quality/calibration and hardware profile depend on checkpoint/device; no explicit Jev drop-in claim; operational ownership is ours. | Кандидат C для privacy-first local pilot and fallback. |
| Laya 0.5.6 | Small self-hosted reader/router, explicit Jev-shaped server, multilingual/domain adaptation path and low local latency claims. [C-022] [C-023] | Quality is checkpoint/language-specific; English router caveats and separate non-commercial continual-learning license need review. | Include only if Vanguard has a multilingual/domain slice that justifies it; do not assume zero-shot ranking. |
| Perplexity Decider v1.3/Flash | Hosted `noul`/`choice`/`score` plus `locate`, optional web grounding and open-weight cards. [C-024] | Different `/v1/decisions` endpoint, provider aliases/grounding and calibration/price coupling; not a drop-in without adapter. | Specialized comparator for locate/web-grounded tasks, not the default adapter backend. |
| OpenJev | Community self-hosted compatibility reference with Jev-shaped API and multiple backends. [C-022] [C-023] | Community maintenance, mixed underlying-model licenses and backend-dependent behavior. | Compatibility/fallback/reproducibility reference, not an automatic production winner. |
| Strong reasoning LLM + structured output | Handles multi-step reasoning, stale-state detection and unusual cases better; broad capability. [C-010] | More latency/cost, output parsing/schema enforcement, less predictable confidence, provider lock-in. | Escalation/fallback, not the hot-path default. |
| Deterministic rules / fixed-label classifier | Cheapest, auditable, reproducible and local; ideal when labels/rules are stable. | Brittle at semantic boundaries; requires maintained rules or labeled data; no broad judgment. | First baseline and final gate; always keep for hard constraints. |

No global winner follows from the evidence. An independent frozen-data benchmark reports different leaders by text/image, calibration, latency and price, while a specialty-domain study reverses the ranking against a strong reasoning model. [C-009] [C-013]

## Recommended decision flow

```text
state + provenance
  -> freshness/schema/scope checks
  -> deterministic deny or safe rule?
       yes -> act / stop without model
       no  -> typed decision model (pinned version)
              -> validate answer + probability map + coverage
              -> confidence and policy thresholds
                   high confidence + low impact -> act
                   uncertainty / stale / unsupported -> stronger reasoner or review
                   provider error / timeout -> fail closed or explicit safe fallback
```

The model must never select an action that the policy layer did not enumerate. For a `choice`, add a companion coverage/fit question or an explicit policy check; do not force a real option merely because the API requires one. For `noul`, retain a review band instead of rounding near 0.5. For every side effect, revalidate target, action, arguments, identity and time window immediately before execution. [C-019] [C-015]

## Provider-neutral adapter contract

The integration boundary should expose an internal result similar to:

```json
{
  "status": "accepted|review_required|unsupported_input|provider_error|timeout|rate_limited",
  "provider": "typesafe|cloudflare|strands|llm|rules",
  "model": "pinned-version-or-rule-id",
  "answers": {},
  "probabilities": {},
  "confidence": null,
  "state_fingerprint": "...",
  "schema_version": "...",
  "latency_ms": 0,
  "usage": {},
  "evidence_ref": "..."
}
```

The adapter owns normalization, response/schema validation, redaction, retries, timeout, logging, and fallback. It must preserve the raw provider response only when policy permits; otherwise store a hash/metadata sufficient for audit. Provider-specific confidence must not be treated as comparable until calibrated on the same held-out Vanguard set.

## Reversible pilot: evidence before default selection

1. Select one low-risk Vanguard workload, such as task routing or whether a worker result needs review. Freeze a representative, time-split dataset with normal, ambiguous, stale-state, prompt-injection, unavailable-provider and adversarial cases. Keep a human-reviewed label and impact severity for each case.
2. Implement the adapter and deterministic baseline first. Run the same requests through pinned Jev 1.14, Clef-flash/Clef, one local Strands checkpoint, and a strong structured-output LLM fallback. Do not send secrets or sensitive project contents until data-region/retention approval exists.
3. Measure: accuracy and macro-F1 where labels exist; ECE, Brier/log loss and reliability curves; selective risk versus coverage at thresholds; error severity; stale-state rejection; injection/security suite; p50/p95/p99 latency; cost/request; timeout/rate-limit behavior; and operator review load.
4. Define pass/fail before looking at the final comparison: 100% schema/error-state handling; no side effect on `review_required`, `unsupported_input`, timeout or provider error; high-impact cases always human-gated; selected candidate must beat the deterministic baseline on the agreed utility metric without worsening severe-error rate or p95 SLA.
5. Run shadow mode, compare provider/model versions, then canary only the low-risk branch. Pin the chosen version, keep a rollback provider, and re-run calibration after any model, prompt, option-label, state-schema or region change.

## Decision

Adopt the architecture now; do not make Jev or another provider a hard dependency yet. Start the pilot with Jev 1.14 and Cloudflare Clef-flash as hosted/open-weight comparators, Strands Decider as the local comparator, rules as the baseline, and a strong reasoning LLM as escalation. Choose the default only after the frozen Vanguard workload demonstrates the safety floor and a favorable selective-risk/cost/latency tradeoff. This is reversible, provider-neutral and consistent with Vanguard's existing review, evidence, memory and external-publication boundaries.

## Evidence limits and open questions

- Public Jev/alternative docs are moving targets; pricing, context, aliases and hosted availability are time-sensitive.
- Vendor benchmarks are useful for hypotheses but not independent proof; several use provider-selected workflows or reference models.
- The current study has no Vanguard workload labels, latency SLA, data-sensitivity classification or deployment budget. Those are required to turn the qualitative recommendation into a model choice.
- The open-model branch still needs a verified matrix for current Laya, Clef self-host, Strands hardware, and any Perplexity/open-weight option; delegated notes are being integrated before final review.

## Sources and traceability

Atomic claims and source records live in `sources.jsonl` and `claims.jsonl`. Primary evidence includes TypeSafe's [System One announcement](https://typesafe.ai/blog/introducing-system-one-models-and-jev), [API schema](https://api.typesafe.ai/docs), [pricing/data policies](https://help.typesafe.ai/articles/5187202169-how-much-does-jev-cost), [Cloudflare Clef docs](https://developers.cloudflare.com/workers-ai/models/clef/), the [Strands Decider repository](https://github.com/strands-labs/strands-decider), and the independent/evaluation papers recorded in the ledgers. Guardrail and evidence handling follow [OpenAI guardrails](https://developers.openai.com/api/docs/guides/agents/guardrails-approvals) and [Codex workflow evidence requirements](https://developers.openai.com/cookbook/examples/codex/iterating-development-workflows-with-codex).
