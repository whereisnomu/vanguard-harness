# Независимые оценки и режимы отказа

Статус: evidence note, 2026-11-28. Большая часть arXiv-материалов — preprint, поэтому их результаты являются проверяемыми сигналами, но не окончательным consensus. Vendor/model-card numbers сохранены как claims своего автора и не смешаны с независимыми измерениями.

## Frozen benchmark

[System One Bench](https://github.com/alilibx/system-one-bench) описывает независимый frozen-data прогон с identical requests: 20 моделей, 16 текстовых и 6 image datasets, EN/FR/AR (`README`, About, lines 117-125). В доступном snapshot:

- Jev 1.14: index 79.3, English 78.8, Arabic 80.3, calibration error 6.0%, median 136 ms, cost $0.028/1,000 calls (`Round 5`, lines 605-616).
- Text/image leaders differ: Decider V1.1 leads the text index, Jev 1.14 leads the image index; Jev is eighth on text in this round (`Round 5`, lines 590-613).
- The benchmark reports provider- and workload-dependent tails: Jev 1.14 p50/p95 136/175 ms; Clef 310/436 ms; Clef-flash 267/437 ms; Decider V1.1 263/605 ms; Kev 552/3,597 ms (`Latency`, lines 617-638).
- In its Jev/OpenAI comparison, Jev and OpenAI each win different suites; overall Jev accuracy was 0.767 vs 0.746 and ECE 0.061 vs 0.098, but OpenAI won several Arabic/emotion suites (`Jev vs OpenAI Decisions`, lines 689-726).
- In Laya vs Jev on this split, Jev led overall 0.755 vs 0.510 and had lower ECE 0.058 vs 0.181, while Laya won AG News. This is a specific zero-/few-shot setup, not a universal Laya quality statement (`Laya vs Jev`, lines 727-750).

Interpretation: the benchmark supports matched evaluation and calibration measurement, not a universal ranking. It also shows why version, language, image/text modality, gateway and measurement host must be fixed before comparing models.

## One-pass and stale-state limits

[What Can't Jev Decide?](https://arxiv.org/abs/2610.24929) evaluates Jev and open replicas on multi-update state and stale summaries. Its abstract and tables report perfect retrieval/selection on simple cases but a falloff with multiple updates; Jev 1.13 had 64% correctness at 16 updates in the shown synthetic table, while stale-summary rejection remained weak. The paper’s Section 5.1 reports confidence separating Jev’s own final-state errors (AUROC 0.83; ECE 0.03) but not inherited stale-summary errors (AUROC 0.53, and 0.26 at `k=2`).

The practical consequence is stronger than “use a higher threshold”: the caller must validate state freshness/provenance and route multi-step consistency checks to a reasoning model or deterministic state machine. Confidence can tell us “the model is uncertain about its judgment”; it cannot certify “the input state is current.”

## Formulation and ordering sensitivity

[Are AI Decision Models Biased?](https://arxiv.org/abs/2610.19619) reports 41,500 Jev responses across cognitive-reflection tasks, five cognitive-bias paradigms, and a pricing experiment. Selected answers were often encouraging, but the adapted conjunction tasks violated the underlying probability rule in 54% of responses and varied by wording and answer order (abstract and reported conjunction result). This is evidence that selected-answer accuracy on familiar items can overstate reliability in production menus.

Required local tests: permute option order, rename labels while preserving definitions, add/remove a `none`/coverage question, vary irrelevant numbers, and compare one-question versus multi-question requests.

## Security and privacy

[Hidden Risks of Jev](https://arxiv.org/abs/2610.04985) evaluates input manipulation, jailbreak inputs, harmful-content detection, AI-generated-text detection and misuse/model-extraction scenarios. The paper reports vulnerabilities to the examined security/privacy threats and describes Jev as a usable decision oracle for both defensive and malicious workflows (abstract; Sections III-VII). A typed output is not an input-sanitization boundary and not a substitute for authorization or policy enforcement.

The Vanguard boundary must therefore keep schema validation, redaction, injection testing, target/action/identity checks, rate limits, audit and human approval outside the model. Provider error, timeout, unavailable review and malformed output are explicit non-acting states.

## Domain transfer and calibration

[Decision and System One models in rheumatology](https://arxiv.org/abs/2610.40318) reports a specialty-domain result in which GPT-6 Sol reached 76.9%, GPT-6 Luna 63.5%, Clef 59.6%, Jev 50.0% and Microsoft-Decision-1 40.4% on RheumBench; Jev’s high-confidence cases were 84.6% correct at probability >=0.90 and it showed overconfidence, while Laya was near chance in both reported benchmarks (abstract). This single study does not settle medical performance, but it is a strong reminder that generic decision benchmarks do not transfer automatically to domain judgments.

## Evaluation protocol for Vanguard

Before choosing a backend, freeze:

1. model IDs and adapters;
2. state schema, option labels and question order;
3. dataset version and time/project split;
4. hardware, warm/cold state, concurrency and network region;
5. token accounting including repeated state, media, retries and grounding;
6. error policy and whether unavailable/review counts as safe or wrong for the workload.

Report accuracy/macro-F1, confusion by severity, ECE/Brier/log loss, selective risk versus coverage, stale-state rejection, option-order sensitivity, adversarial/injection outcomes, p50/p95/p99 latency, cold-start/restart behavior, cost/request and human review load. Keep a deterministic rule/classifier baseline and a strong reasoning-model fallback in every run.

## Evidence limits

- The benchmark and papers use different datasets, versions and interfaces; the numbers are not one common leaderboard.
- Several papers are preprints; vendor/model-card tables are not independent replication.
- Public results do not contain Vanguard’s own Russian/multilingual, Git-task, review and recovery distribution.
- Therefore the correct conclusion is a matched local pilot with a safety floor, not a market-wide winner.
