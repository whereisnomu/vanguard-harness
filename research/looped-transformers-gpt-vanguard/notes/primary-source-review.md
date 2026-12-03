# Primary source review: looped Transformers

**Checked:** 2026-12-03. **Purpose:** answer whether a looped model can be used through Vanguard and whether this supports an expectation of better answers. This is a representative source review, not an exhaustive systematic review.

## Terminology and mechanics

“Looped Transformer” is a family, not one single design. The common depth-loop version re-applies a shared learned stack to a hidden representation. Parameter storage stays roughly fixed for the recurrent block, while FLOPs and latency rise with more loops. KV memory can also rise if each loop has its own cache; Dory's last-loop cache is a model/runtime-specific optimization, not a free property of every looped model. [S-001] [S-005] [S-007]

Three nearby designs should not be conflated:

- **Shared depth recurrence:** the same block refines the hidden state multiple times for a token; Dory is a current trained example. [S-005]
- **Temporal/state recurrence:** RLT feeds the prior token's final decoder state into the current token's update, so the recurrent path grows with sequence length. [S-004]
- **Layerwise recurrent memory:** The Recurrent Transformer recurs key/value memory within each layer; it is related but architecturally distinct. [S-010]

A user-facing chat loop that calls an unchanged GPT endpoint again is not the same mechanism: it has no access to the model's hidden states or tied layer weights. It can be a useful orchestration strategy when paired with tools/verifiers, but it does not turn the endpoint's model into a looped Transformer. [S-005] [S-015]

## Software-level test-time refinement

The user's clarified objective is to get more useful inference-time computation, not necessarily tied-weight recurrence. A repeated-call workflow can do that: draft with the same model, critique against a task rubric, incorporate evidence from a verifier or tools, revise, then stop after a bounded number of passes. The model weights stay unchanged; each pass is a new forward request that can improve the visible answer when it receives concrete feedback.

Self-Refine reports that a single LLM can generate, critique and refine its own outputs across seven tested tasks, with reported improvement over one-pass generation and no additional training. This is positive evidence for the technique on those tasks, not a universal promise. [S-017]

The counterevidence matters: ICLR 2024 work reports that intrinsic self-correction without external feedback can fail or degrade reasoning; a separate GPT-4 study found self-critique collapsed on three tested reasoning/planning tasks, while sound external verification helped. Design the loop around new feedback—test failures, cited source passages, calculator results, explicit constraints—and limit the revisions. [S-018] [S-019]

In Vanguard, LocalWorker already supports repeated model turns and tool-result feedback. A useful reinforcement is a controller-gated repair after an observed check failure, not an ungrounded reviewer pass. This is software-level test-time scaling, not a Looped Transformer architecture. At the time of the initial source review, the current default was Hermes/gpt-6.2-sol and the Codex Luna route was only a candidate. [S-014] [S-015] [S-016]

## Local route check and implementation update (2026-12-04)

- Read-only `codex debug models` reported `gpt-6-luna`, `supported_in_api: true`, and supported reasoning levels including `max`.
- `codex login status`, reduced by Vanguard to an identity category, reported `chatgpt`.
- These establish local route/catalog availability, not a live inference call or quality improvement.
- This checkout now defaults to Codex CLI `gpt-6-luna` at `reasoning_effort=max`. Controller-run acceptance failures can trigger one bounded repair call; the controller then reruns all checks. See `harness.toml` and `docs/specs/verified-reasoning.md`.

## What the experiments establish

- The ICML 2023 programmable-computer construction shows what looped Transformers can represent with programmed weights. It is not evidence that a pretrained general-purpose GPT can be switched into a looped mode. [S-001]
- The ICLR 2025 length-generalization study uses adaptive steps for iterative RASP-L tasks such as parity/addition/copy. This supports the architectural inductive bias on structured tasks, not a blanket gain on conversational QA. [S-002]
- The COLM 2026 recurrent-depth study reports systematic and depth generalization in from-scratch controlled experiments; it also reports overthinking, where too much recurrence degrades predictions. [S-003]
- RLT compares eight-layer allocations on six algorithmic tasks across three seeds. It reports substantial length extrapolation on parity, permutation tracking and modular arithmetic; ablations show that results depend on recurrent feedback and task. Chunked feedback preserves some tasks but sharply hurts permutation tracking. [S-004]
- Dory1.0-4B is the most practical current example: an NVIDIA 4B-parameter looped normalized-GPT model, pretrained on 6T tokens and post-trained for mixed loop counts. NVIDIA reports one-to-four-loop gains on SWE-Bench Verified (50.3% to 61.8%), Terminal-Bench 2.1 (12.5% to 22.2%) and GDPval-AA v2 (815 to 967 Elo), while AA-Omniscience accuracy stays about 10%. That is promising but task-dependent vendor evaluation; several rows have only one repeat, and independent replication is not established by these sources. [S-005] [S-006]
- A recent weight-rewriting preprint reports that a model trained at four loops can be modified to extrapolate deeper on GSM8K/MATH-500. The same paper says the original model's accuracy peaks near training depth and falls when over-looped. This is an emerging, narrow math result, not a general capability guarantee. [S-009]

Training matters. Dory used loop-count sampling, long pretraining, SFT and RLVR; DeepLoop studies residual-scaling changes for stable recurrent depth. The papers do not support adding a Python loop around arbitrary pretrained GPT weights as a quality fix. [S-005] [S-008]

## Vanguard compatibility

The current harness.toml has a backend=local model profile with a configurable OpenAI-compatible base_url. ChatClient sends /chat/completions with model/messages and tool schemas; the runner already uses this bounded client. A Dory server can therefore be exposed as an alternative local profile, leaving orchestration intact. Sources: [S-014] [S-015] [S-016].

Dory support in vLLM was merged into upstream main on 2026-10-25. NVIDIA's model card still contains an older note saying to install from the PR until release support lands, so check the installed vLLM release rather than copy the stale instruction. The llama.cpp Dory PR was still open at review time and lists limits: Metal untested, long-context qualification incomplete, and K<=4. [S-006] [S-012] [S-013]

A fixed loop count is straightforward: launch one Dory endpoint configured for the chosen loop count and point a Vanguard backend=local profile at it. Vanguard's current ChatClient does not expose a Dory-specific per-request loop parameter, so adaptive per-task routing would need separate endpoints/profiles or a small client/config extension. The model card lists English as the supported language; it provides no evidence of improved Russian answers. [S-006] [S-015]

## Interpretation and next step

**Feasible:** Yes; Dory can run as a model backend outside the Vanguard controller.
**Expected answer-quality gain:** Plausible on some coding/agentic/reasoning tasks with trained recurrence; not a general guarantee and unproven for Russian.
**Recommended pilot:** if suitable GPU/runtime is available, compare the same Dory checkpoint at 1, 2 and 4 loops on a small, fixed, privacy-safe sample of real Vanguard tasks. Include tool-call correctness, blind answer quality, task pass rate, wall-clock latency and token/compute cost. Include Russian prompts as a separate slice. Compare against both Dory at one loop (isolates the effect of recurrence) and the current Vanguard profile (tests product value). Route only a task role to Dory if that measured slice improves enough to pay for extra compute. [C-007] [C-009] [C-010] [C-011] [C-012]
