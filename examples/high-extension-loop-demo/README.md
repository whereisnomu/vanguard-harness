# Fixed and recurrent depth in Python

This standard-library-only demo uses deterministic integer states and affine updates of the form `a * x + b`. Each update consumes the previous state. The fixed baseline applies `x + 2`, `3 * x + 1`, and `2 * x - 1` in that order. The recurrent path applies the same `2 * x + 1` transformation on every pass.

## Reproduce the demo

From the repository root, run the demo and test suite:

```sh
python -m loopdemo --loops 3
python -m unittest discover -s tests
```

The demo prints:

```text
Fixed trace: 0 -> 2 -> 7 -> 13
Fixed effective depth: 3
Fixed unique parameter sets: 3
Recurrent trace: 0 -> 1 -> 3 -> 7
Recurrent effective depth: 3
Recurrent unique parameter sets: 1
```

## Python interface

`loopdemo.run_fixed(initial=0)` and `loopdemo.run_recurrent(loops, initial=0)` return immutable results with `states`, `effective_depth`, and `unique_parameter_sets`. The `states` tuple contains the initial integer followed by the state after each update. `loops` must be a positive integer. Zero, negative integers, non-integers, and booleans raise `ValueError` in Python. The CLI requires `--loops` and exits with a nonzero status for an invalid depth. The fixed baseline always has depth three.

## What the counts mean

Effective depth counts updates. The unique parameter-set count counts distinct `(a, b)` pairs. Sharing a pair lets recurrent depth grow while the model still uses one unique parameter set. Each extra pass depends on the preceding state, so it adds sequential computation and can increase latency. Saving the full trace also increases memory use. For `loops` passes the tuple stores `loops + 1` entries, and the memory per integer can grow as the values get larger.

This affine numeric abstraction implements no attention, Transformer, LLM, or proprietary GPT architecture. It measures neither model quality nor latency and provides no quality or speedup guarantee.

## Research anchors

- Saunshi et al., *Reasoning with Latent Thoughts: On the Power of Looped Transformers* (ICLR 2025), report that looped Transformers substantially outperformed fixed models of the same unlooped depth on many synthetic reasoning tasks and nearly matched fixed models of the same effective depth. They also report competitive results against the latter on many downstream language-model reasoning tasks. The supplied forum was inaccessible during source review, so its exact record remains unverified. The official proceedings abstract verifies the publication and comparisons. [Supplied OpenReview forum](https://openreview.net/forum?id=3b6624b631e0aa8b60e9db8890eda637165a01fa), [ICLR proceedings abstract](https://proceedings.iclr.cc/paper_files/paper/2025/hash/2676109d49d1eb26d6bc584a8f556305-Abstract-Conference.html)
- Geiping et al., *Scaling up Test-Time Compute with Latent Reasoning: A Recurrent Depth Approach* (NeurIPS 2025), show how recurrent blocks vary test-time depth and compute. They report gains on their proof-of-concept model with additional compute, especially for math and coding. The supplied PDF exceeded the browser tool’s retrieval size limit, so the evidence comes from the official proceedings abstract. [Supplied NeurIPS PDF](https://proceedings.neurips.cc/paper_files/paper/2025/file/3b01972cf31e6fa0fe29e4b8b5c2a0a1-Paper-Conference.pdf), [NeurIPS proceedings abstract](https://proceedings.neurips.cc/paper_files/paper/2025/hash/3b01972cf31e6fa0fe29e4b8b5c2a0a1-Abstract-Conference.html)
- Kohli et al., *Loop, Think, & Generalize: Implicit Reasoning in Recurrent-Depth Transformers* (2026 arXiv preprint, with COLM 2026 acceptance listed in the arXiv comments), report that extra inference-time recurrence helped models generalize to deeper reasoning compositions in controlled experiments. They also report overthinking, where excessive recurrence degraded predictions and limited generalization to very deep compositions. [arXiv abstract](https://arxiv.org/abs/2604.07822)

See [research/evidence.md](research/evidence.md) for evidence locators and the limits of each finding.
