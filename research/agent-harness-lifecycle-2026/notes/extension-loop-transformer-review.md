# “High extension loop transformer” — terminology and safe pilot

**Checked:** 2026-11-28  
**Status:** research note for task planning; this is not a claim that a GPT model was modified.

## Terminology

I did not find an authoritative architecture or paper with the exact name **“high extension loop transformer”** in exact-phrase searches. The closest well-defined family is called **looped Transformer**, **recurrent-depth Transformer**, or **looped language model**. A related but distinct 2026 paper is named **Recurrent Looped Transformer (RLT)**. Do not rename these as “high extension loop” unless the user supplies a specific source using that term.

The simplest looped-Transformer abstraction reuses the *same learned block* over several depth iterations:

```text
h₀ = embed(input)
hᵢ₊₁ = shared_block(hᵢ, input)
output = readout(h₀ … hₖ)
```

Increasing `k` increases effective computation depth while keeping the block's parameter count fixed. This does **not** make compute or activation/KV memory free; more iterations mean more inference work. Some architectures learn/adapt the loop count, and some carry intermediate states between tokens. Those are separate design choices.

RLT is specifically a causal encoder plus a recurrent decoder: for each token, the decoder combines that token's encoder representation with the previous token's final decoder state. This is temporal state recurrence, not merely repeatedly prompting an ordinary GPT chat endpoint. A wrapper around ChatGPT cannot reach into GPT's hidden Transformer layers and tie their weights; it can only orchestrate software-level steps or call model outputs repeatedly.

## Primary evidence and limits

- Giannou et al., [Looped Transformers as Programmable Computers](https://proceedings.mlr.press/v202/giannou23a.html), ICML 2023 / PMLR: gives a constructive architecture with programmed weights and repeated blocks; demonstrates small algorithmic programs, not a general pretrained GPT with a toggleable loop.
- Fan et al., [Looped Transformers for Length Generalization](https://openreview.net/forum?id=PEdOdntGJG), ICLR 2025: studies adaptive loop steps on iterative RASP-L tasks, with trained models and task-specific algorithmic supervision. This is learned neural computation, not a claim that asking ChatGPT to repeat itself implements the architecture.
- Zhang et al., [Recurrent Looped Transformer](https://arxiv.org/abs/2610.07591), arXiv preprint submitted 2026-10-06: proposes an encoder/recurrent-decoder split, evaluates algorithmic state-tracking tasks, and reports strong length generalization under its experimental setup. It is a preprint result and is not evidence that ChatGPT uses RLT.
- Sesodia et al., [Inside the Loop: A Mechanistic Study of Weight-Tied Transformers on Depth-Bound Algorithmic Tasks](https://arxiv.org/abs/2610.24135), arXiv preprint submitted 2026-10-16: examines permutation traversal and compares a looped model with an untied model at matched effective depth. The authors report that iteration count can implement successive algorithmic steps; this remains bounded experimental evidence, not a universal result for deployed LLMs.
- The paper [The Recurrent Transformer: Greater Effective Depth and Efficient Decoding](https://arxiv.org/abs/2604.21215) is another related architecture, but it changes per-layer attention/KV recurrence. It should not be conflated with looped shared-block depth or RLT's recurrent decoder.

## Best bounded Vanguard pilot

Treat “high extension loop” provisionally as a request for a **software simulation of shared-block recurrent depth**, and make the terminology assumption explicit in the task spec. Do not claim to emulate GPT internals. A safe, low-dependency implementation task for Codex CLI is:

1. Build a pure-Python toy runner for directed-permutation traversal: state is a vertex, and one shared `step(state, mapping)` moves it by one edge. Reapply that same function for a configurable number of loop iterations.
2. Record the intermediate state after every iteration and stop at the declared depth. Keep the simulator, small demo, and tests in one independently reviewable slice.
3. Compare the final state with a simple oracle (`mapping` composed `depth` times). Include depths seen only in tests/demo that are longer than the example's short path, while describing this as deterministic algorithmic extrapolation, not learned length generalization.
4. Make a separate reference showing parameter/count semantics: the shared implementation stores one transition rule; an unrolled illustration stores a transition slot per depth. State clearly that Python function reuse is only an analogy for neural weight tying.
5. Use only Python's standard library and deterministic tests; no weights, model downloads, external APIs, or local LLM. Run the project checks through Vanguard with `--profile codex` for both planning and execution.

Acceptance evidence: exact intermediate-state trace, oracle agreement for depths 0 and 1 and several larger depths, bounds/error handling for invalid mappings/depth, and a test proving that one shared transition function was called once per loop iteration. A passing simulation demonstrates the *mechanics of iterative state update*, not Transformer attention, training, GPT capability, performance gains, or architectural identity.

## Why this is a good first experiment

The permutation-hop task matches the algorithmic abstraction used in depth-bound looped-Transformer analysis, is easy to independently verify, and avoids a heavyweight tensor stack. It lets the Vanguard test exercise Codex planning → small task contract → isolated worktree → tests → integration without spending effort on downloading model weights. If the user meant another named design, resolve that before building a more ambitious simulator.
