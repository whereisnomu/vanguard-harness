# Research charter

## Primary question

Что реально показывает статья Habr о возможности запускать 1,5-триллионную плотную LLM на RTX 3080, где в её расчётах проходит граница между теоретической вычислительной мощностью и реальной памятью, и насколько подтверждены предлагаемые выводы об удешевлении локального ИИ и обучения?

## Scope and exclusions

- Scope: explain the article's core thought experiment about RTX 3080 compute versus memory bandwidth, distinguish theoretical ceilings from runnable hardware, check the most consequential hardware and arithmetic assumptions against primary/official sources, and assess the article's supporting examples about compression, local inference, and the wtable-lm preprint. Identify which conclusions are calculations, demonstrated results, or speculation.
- Exclusions: exhaustive verification of every product comparison and market forecast, hands-on benchmarking of GPU/model combinations, investment advice, and treating projected model quality or GPU throughput as measured fact. The article is analyzed as of 2026-12-03.

## Bounded subquestions

1. What is the argument of the Habr article, and what exactly does “RTX 3080 can run 1.5T” mean in its idealized calculations?
2. Do the bandwidth, compute-throughput, quantization-size, and kernel-launch estimates follow from stated assumptions and official hardware specifications?
3. What evidence supports the article's claims about local inference through compression/distillation and about the 2026 wtable-lm preprint? How far can those results scale?
4. Which economic/market conclusions are supported evidence versus editorial scenarios or unverified claims?

## Risk and limits

- The article is a secondary, technically detailed argument, not a benchmark report.
- Hardware ceilings do not establish end-to-end software performance; exact model architecture, kernels, quantization format, context/KV cache, power, and memory capacity matter.
- Preprints and project demos are preliminary evidence; small-scale results do not prove scale-up to frontier models.
- Current market/IPO statements are time-sensitive and will be checked against primary records or marked unverified.

## Completion criteria

- Each substantive conclusion is linked to one or more source records and a specific locator.
- Contradictory or missing evidence and unresolved questions are made explicit.
- A reviewer can trace the synthesis back through claims to sources.
- Explain the article's counterfactual ceilings separately from what fits on a 10 GB RTX 3080.
- Check the core hardware numbers against official NVIDIA documentation and the new architecture example against its preprint/source code.
- Vanguard validation passes for the research workspace.

## Research owner and start date

- Owner: user
- Started: 2026-12-03T13:38:18.823582+00:00
