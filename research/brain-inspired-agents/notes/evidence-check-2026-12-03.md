# Source checks for the benchmark readiness review

Date: 2026-12-03. Scope: source records S-021, S-037 and S-038 and claims C-010/C-017.
The structural research validator covers all 38 source records and 17 claims; this web
check opened only these three URLs, so it does not assert that every source link or locator
was externally rechecked.

- **S-021 / C-010:** the [arXiv record](https://arxiv.org/abs/2610.24453) identifies
  *Hippo: Training-Free Agent Self-Evolution via Hippocampal Replay*, submitted 2026-10-17
  and revised as v2 on 2026-10-29. The source ledger now records both dates. The claim stays
  `unverified` with low confidence because a preprint does not demonstrate transfer to Vanguard.
- **S-037 / C-017:** the [Hermes provider guide](https://hermes-agent.nousresearch.com/docs/integrations/providers)
  currently documents the OpenAI Codex GPT-6.2 route separately from its Codex fallback. Its
  locator and access date are updated in the source and claim ledgers.
- **S-038 / C-017:** the [Hermes Bedrock guide](https://hermes-agent.nousresearch.com/docs/guides/aws-bedrock)
  currently lists `openai.gpt-6-luna` and `openai.gpt-5.6-luna`. This supports the route/model
  distinction in C-017; it does not establish account access, region availability or permission
  to invoke either model.

The research validator checks record shape and claim-to-source IDs, not URL availability. The
three direct checks above are source spot checks, not a complete external audit of the ledger.
During these source checks, no credentials were read and no model/provider call was made. A
separate later Codex CLI probe is recorded in
[`live-smoke-2026-12-03.json`](live-smoke-2026-12-03.json).
