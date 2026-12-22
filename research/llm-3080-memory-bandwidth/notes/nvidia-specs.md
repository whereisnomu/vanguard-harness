# RTX 3080 hardware premises (official NVIDIA sources)

Accessed 2026-12-03. This note checks specification ceilings and CUDA Graph behavior only; it is not a benchmark and does not establish achievable LLM tokens/s.

## Relevant official records

1. **GeForce RTX 3080 Family of Graphics Cards**, NVIDIA product specs: https://www.nvidia.com/en-eu/geforce/graphics-cards/30-series/rtx-3080-3080ti/ — page footer ©2021 NVIDIA; current specs table, lines 357–369. The page lists both 10 GB and 12 GB RTX 3080 variants, so variant must be specified.
2. **NVIDIA Ampere GA102 GPU Architecture Whitepaper**, NVIDIA, V1: https://www.nvidia.com/content/dam/en-zz/Solutions/geforce/ampere/pdf/NVIDIA-ampere-GA102-GPU-Architecture-Whitepaper-V1.pdf — Table 2, printed p. 12 / rendered lines 227–259, specifically the “GeForce RTX 3080 10 GB Founders Edition” column; Tensor Core discussion, printed p. 22 / lines 493–563.
3. **CUDA Programming Guide 13.4.2, §4.2 CUDA Graphs**, NVIDIA: https://docs.nvidia.com/cuda/archive/13.4.2/cuda-programming-guide/04-special-topics/cuda-graphs.html — §4.2, lines 60–63.

## What NVIDIA specifies for the 10 GB RTX 3080

The 10 GB Founders Edition table gives 10,240 MB GDDR6X, a 320-bit interface, 19 Gbps memory data rate and 760 GB/s peak memory bandwidth (whitepaper Table 2, lines 233–259). It lists 68 SMs, 8,704 CUDA cores and a 1,710 MHz boost clock (lines 239–245). NVIDIA’s current product page also lists 10 GB / 12 GB variants and 8,704 / 8,960 CUDA cores respectively (lines 357–366); the 12 GB variant is not the 10 GB card.

The same whitepaper lists these *peak arithmetic rates* for the 10 GB RTX 3080 (Table 2, lines 246–255):

- FP32 non-Tensor: 29.8 TFLOPS (often rounded to 30 TFLOPS).
- FP16 Tensor, FP16 accumulation: 119 dense / 238 sparse TFLOPS.
- FP16 Tensor, FP32 accumulation: 59.5 dense / 119 sparse TFLOPS.
- INT8 Tensor: 238 dense / 476 sparse TOPS; INT4 Tensor: 476 dense / 952 sparse TOPS.

These are not interchangeable measures. The whitepaper says structured sparsity can double Tensor Core throughput by skipping zero-valued elements (printed p. 21, lines 495–498 and p. 22, lines 543–546); therefore sparse peak figures require that supported sparsity pattern and are not the generic dense-model rate. The document also states that application-level gains vary with the instruction mix (printed p. 10, lines 200–201). TFLOPS/TOPS are hardware ceilings under specified operation formats, not measured LLM tokens/s.

## Capacity versus an idealized bandwidth calculation

For a dense 1.5-trillion-parameter model, raw weight storage alone is approximately:

- 4-bit: 1.5e12 × 0.5 byte = 750 GB decimal (about 698.5 GiB).
- 8-bit: 1.5 TB decimal.
- 16-bit: 3 TB decimal.

The 4-bit raw payload is about 70 times the 10 GiB card capacity in NVIDIA’s 10,240 MB table, before quantization scales/metadata, KV cache, runtime buffers or other allocations. Thus it cannot reside wholly in that card’s VRAM at those assumptions. This is a capacity calculation, not a proof that no CPU-offload, storage-streaming, multi-GPU, or other implementation could execute some version of the model.

If an idealized decode step had to stream all 750 GB of 4-bit weights once from VRAM per generated token, then 750 GB ÷ 760 GB/s ≈ 0.99 seconds is a theoretical lower bound per token at the *peak* bandwidth, before any other traffic or overhead. It is not a performance prediction: the assumption about bytes read, caching/reuse, quantization format, model implementation and sustained bandwidth must be demonstrated by a benchmark. The arithmetic ceiling and the fact that the model weights do not fit are separate questions.

## CUDA Graphs and kernel-launch overhead

NVIDIA’s CUDA Programming Guide §4.2 says ordinary stream kernel launches require host-driver setup; that cost can be a significant fraction for short kernels. A graph lets an application define a workflow once, instantiate it, then repeat it, reducing CPU launch costs because setup is done in advance (lines 60–63). This supports the qualitative claim that graphs can help a launch-bound workload. The cited documentation gives no universal per-kernel microsecond saving and does not guarantee a particular end-to-end speedup. It describes reducing CPU submission overhead; it does not increase VRAM capacity, the 760 GB/s memory interface, or the GPU’s arithmetic peak. Exact effect requires profiling the actual software, GPU, and workload.

## Limits of this check

NVIDIA’s product/architecture documents establish nominal capacity, peak interface bandwidth, architecture-level peak arithmetic rates, and the intended CUDA Graph mechanism. They do not establish how many usable bytes remain after display/runtime allocations, sustained application bandwidth, an LLM kernel’s achieved throughput, the time to load/offload weights, or the end-to-end generation rate. No RTX 3080 benchmark was run for this note.
