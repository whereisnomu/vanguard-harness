# Synthesis: looped Transformers in Vanguard

**As of 2026-12-03**

## Short answer

For the goal you clarified—spend more inference-time compute to improve difficult answers—yes, Vanguard can do that with software-level iterative refinement using the same GPT model. It does not create shared hidden-layer recurrence like a Looped Transformer, but it can produce a similar product benefit on tasks where a second pass finds and fixes real issues. [C-013] [C-014] [C-015]

Separately, Vanguard can use a genuinely looped Transformer as an alternate model backend; that requires loop-capable weights and a compatible runtime. [C-001] [C-008] [C-009]

A concrete current candidate is **NVIDIA Dory1.0-4B**, which NVIDIA calls a looped normalized-GPT model. That is a new open-weight NVIDIA model, not evidence that OpenAI's GPT or ChatGPT has changed architecture. Dory shares a recurrent block and supports inference at different loop counts from one checkpoint. [C-006]

## What “looped” means

In the basic form, the model reuses the same learned block several times, refining a hidden state at greater effective depth. This keeps recurrent-block parameter storage fixed while increasing computation per token. Cache cost depends on implementation. Dory has a special last-loop KV-cache mode; ordinary looping can keep separate caches per loop. [C-001] [C-002]

There are several related but different architectures. RLT carries decoder state forward from token to token; The Recurrent Transformer recurs layerwise KV memory. Results from one family should not automatically be attributed to another. [C-003]

## Alternative: iterative inference with the same GPT

The same model can make a first-pass draft, critique it against a specific rubric, consume new evidence from tools or a verifier, then revise. Self-Refine evaluated this pattern with one LLM acting as generator, critic and refiner across seven tasks and reported gains over one-pass generation without additional model training. [C-013] [S-017]

But “think harder” on its own is unreliable. ICLR 2024 research found self-correction without external feedback could fail or reduce reasoning accuracy; a separate GPT-4 study found self-critique collapsed on its tested planning/reasoning tasks while sound external verification helped. The useful loop should add checkable feedback—tests, retrieved source passages, a calculator, a rubric, or a domain verifier—and have a small pass limit and stopping rule. [C-014] [C-017] [S-018] [S-019]

## What quality evidence says

Looped Transformers have sound theoretical and experimental motivation. Earlier work demonstrates programmable computation and length generalization on algorithmic tasks; recent controlled studies report improved extrapolation on parity, permutation tracking, arithmetic and compositional reasoning. These tasks have clear iterative structure, so they do not prove that every natural-language answer will improve. [C-004]

Dory offers the strongest practical evidence in the reviewed set. NVIDIA reports that, on the same model, moving from one to four loops improved SWE-Bench Verified from 50.3% to 61.8% and Terminal-Bench 2.1 from 12.5% to 22.2%. Some results barely changed: AA-Omniscience stayed near 10%. These are NVIDIA's own benchmark results, with limited repeats for some tasks, so treat them as promising evidence, not an independent guarantee. More recurrence also costs more inference compute, although Dory reports fewer generated tokens on several agentic tasks. [C-002] [C-007]

Too many loops can make answers worse. Recurrent-depth papers report overthinking or accuracy falling beyond the model's trained loop depth. The model must be trained and post-trained to use recurrence well; a wrapper loop around an existing GPT API is a different technique. [C-005] [C-008]

Dory is listed as English-only. Its benchmark results do not establish better Russian-language answers. [C-011]

## How it fits Vanguard

The existing local profile accepts an OpenAI-compatible base_url, and ChatClient sends /chat/completions requests with tool schemas. So a supported Dory server could be added as another backend=local profile; no architectural rewrite of the Vanguard controller is needed. A fixed loop count can be configured at server launch. Per-task loop selection is not exposed by the current client, so it would require separate endpoints/profiles or a small extension. [C-009]

For iterative refinement, the existing LocalWorker already makes repeated model calls, carries message history forward and resumes after tool results. It already uses tool/check results as feedback. The implementation in this checkout now defaults new Vanguard tasks to Codex CLI with `gpt-6-luna` and `reasoning_effort=max`; after a controller-run acceptance failure, it permits one repair call with bounded diagnostics and reruns every acceptance check. This is a software-level verifier-gated loop, not shared hidden-layer recurrence. The GPT-6 Luna route and `max` effort were confirmed in the local read-only Codex model catalog, and Codex reports an active ChatGPT login; no live inference or quality result has been recorded. [C-015] [C-016]

Runtime status needs a version check: the Dory model card's vLLM note is stale, because Dory support was merged into vLLM main on 2026-10-25. The llama.cpp Dory support PR remained open at the time checked and lists incomplete platform/long-context qualification. [C-010]

## Recommendation

For the stated goal, use Luna Max with an **evidence-gated repair**: no extra call when controller checks pass; on a concrete failing check, provide bounded diagnostics, allow one correction, then rerun the full check set. This avoids relying on free-form self-critique. The pilot currently covers coding tasks with executable checks; compare it to one-pass Luna Max on a fixed task set, including accepted quality, pass rate, errors, latency and reported tokens before claiming a gain. [C-013] [C-014] [C-017]

If you also want to test native looped weights, Dory can remain an optional backend for coding or tool-heavy tasks, compared at one, two and four loops. [C-012]

The research workspace remains in review at research/looped-transformers-gpt-vanguard/. The remaining practical question is whether the bounded repair policy improves accepted results on a representative task set enough to justify its latency and extra call on failures.
