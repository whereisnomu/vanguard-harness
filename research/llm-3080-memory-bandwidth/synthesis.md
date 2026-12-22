# Research synthesis

## The article and its main point

The exact user URL is a 3 December 2026 Habr article about RTX 3080 and a hypothetical 1.5T-parameter language model, not the earlier CIT8 article. The page's canonical URL is [S-001]. The article's central insight is that single-user autoregressive decoding can be limited more by moving every model weight for each token than by raw arithmetic throughput.

The 1.5T figures are **thought experiments**, not a claim that the 10 GB RTX 3080 can run that model as shipped. In the first scenario memory has unlimited capacity but keeps the GPU's 760 GB/s bandwidth; 750 GB of 4-bit weights streamed per token gives a theoretical ceiling of roughly one token per second. In the second scenario, memory also becomes instantaneous, so peak compute gives about 37 tokens/s FP16 or 126 tokens/s INT4. The article explicitly removes the constraints that prevent the card from holding and feeding the model. The distinction is captured in [C-001]–[C-004].

NVIDIA's GA102 whitepaper confirms the key 10 GB RTX 3080 values: 10,240 MB GDDR6X, 760 GB/s, 119 dense FP16 Tensor TFLOPS and 476 dense INT4 Tensor TOPS. A 1.5T dense model at 4 bits requires about 750 GB raw, over 70 times the card's memory before metadata, runtime allocations, or KV cache [S-002]. NVIDIA also lists 952 INT4 TOPS with 2:4 sparsity. Habr's prose labels 476 as a sparse rate, while its 126-token/s table uses 476 as a dense rate; the table math and prose therefore disagree on the hardware label [C-005].

## Which practical directions are supported

The article surveys lower-bit weight formats, more efficient attention/KV-cache designs, cache quantization/offload, longer reasoning from smaller models, distillation/RAG, and a preprint about precomputed tables. These are valid optimization directions, but the article's extrapolations go beyond demonstrated results:

- CUDA Graphs can reduce host-side submission overhead for repeated workloads; NVIDIA describes the mechanism, but the article's 2 μs per dependent kernel is a chosen estimate, not a universal guarantee [S-004] [C-006].
- The cited “2 bits of factual knowledge per parameter” result is about controlled factual-tuple datasets. It does not show that arbitrary trained weights can be quantized to 1.5–2 bits without meaningful quality loss. Quantization studies show model- and task-specific tradeoffs [S-007] [S-008] [C-007].
- The wtable-lm result is a version 1 non-peer-reviewed preprint: a 103M transformer plus 7.96 GiB of corpus-statistics tables, with the transformer trained on an A100. It does not test a 1.5T model, an RTX 3080, or frontier-level quality. The reported “1.5× larger” equivalence is a scaling-law estimate; gradient training still applies to the small transformer [S-005] [S-006] [C-008] [C-009]. The repository README and paper also report different perplexity scales without fully explaining the normalization difference.
- TurboQuant is supported by Google Research's experiments on named models/benchmarks, but exact KV-cache savings depend on architecture, context, and quantization settings. The article's 1–2 GB cache estimate for 200–400K tokens is not universal [S-009] [C-011].
- A 30B model at 1.5–2 bits has about 5.6–7.5 GB of raw weight payload. That leaves limited room on a 10 GB card for metadata, runtime buffers, and KV cache; the article's roughly 100-token/s estimate is a bandwidth ceiling, not a measured result [C-010].

The listing date of Anthropic on Nasdaq under ANT is confirmed by the issuer. The article's predictions that compression will strand infrastructure or alter market valuations are conditional scenarios, not findings from the hardware arithmetic or the wtable-lm experiment [S-010] [C-012] [C-013]. Likewise, a local 30B–100B model reaching current 1.5T-model quality is a possible direction, not demonstrated by the evidence reviewed here [C-014].

## Overall assessment

The article is useful for understanding why memory bandwidth matters during token-by-token decoding and why compression and cache design can improve local inference. Its headline is easy to misread: the article does not show that a 1.5T dense model practically runs on an RTX 3080. Its numerical result is a pair of upper-bound thought experiments. The practical ideas are plausible, while frontier-model equivalence and industry-wide economic effects remain unproven projections.

## Remaining questions

- No end-to-end benchmark was run on an RTX 3080 for the article's 30B–100B, 1.5–2-bit, long-context scenarios.
- The exact implementation assumptions behind the article's 5-kernel/layer and 2 μs launch-delay model remain unverified.
- The discrepancy between the wtable-lm README's and preprint's perplexity values needs clarification before treating them as directly comparable.
