# Official guidance on context, history, and handoffs

Access date for all pages: 2026-12-10. The labels `OPS-1`…`OPS-7` are local note references;
the coordinator should assign stable `S-*` IDs when integrating the shared source ledger.

## Source observations

### OPS-1 — OpenAI, “Unrolling the Codex agent loop”

- URL: <https://openai.com/index/unrolling-the-codex-agent-loop/>
- Publisher/author: OpenAI; Michael Bolin, with Codex team acknowledgements. The opened page did
  not expose a publication date in its body; its footer is © 2015–2026.
- Type/status/trust: official engineering description of Codex CLI implementation; high trust for
  the described agent-loop behavior, not an independent evaluation and not a direct Codex Desktop
  contract.
- Locator: “Model inference” (lines 64–88); context management (lines 673–677).
- Observation: The page says Codex CLI sends requests through the Responses API and represents a
  turn as a growing input list. It describes compaction replacing that input with a smaller,
  representative list; the API compaction item is opaque/encrypted, and Codex automatically invokes
  the endpoint when `auto_compact_limit` is exceeded.
- Interpretation/limit: This establishes a compaction mechanism in the described Codex CLI loop. It
  does not establish that Vanguard can inspect or trigger compaction in the user's Codex Desktop
  chat, nor that the compacted representation retains every task-critical fact.

### OPS-2 — OpenAI Developers, “Codex Prompting Guide”

- URL: <https://developers.openai.com/cookbook/examples/gpt-5/codex_prompting_guide>
- Publisher/authors/date: OpenAI Developers; Noah MacCallum and Brian Fioca; 2026-02-25.
- Type/status/trust: official model/API integration guide; high trust for its stated scope.
- Locator: opening scope at lines 32–45; “Compaction” at lines 205–213.
- Observation: The guide explicitly says it is for using the Codex-tuned model directly through the
  API. It describes first-class Responses API compaction as supporting long trajectories and says
  the compacted items can carry key prior state with fewer conversation tokens.
- Interpretation/limit: Useful guidance for a Codex-based agent implementation, but it is not a
  specification of Codex Desktop’s private transcript storage or a guarantee against semantic
  loss. The guide's performance language is vendor guidance, not a controlled comparison.

### OPS-3 — OpenAI API, “Compaction”

- URL: <https://developers.openai.com/api/docs/guides/compaction>
- Publisher/date: OpenAI API documentation; no page publication/version date exposed; current page
  reviewed 2026-12-10.
- Type/status/trust: official API reference/guidance; high trust for API behavior.
- Locator: “Overview” and “Server-side compaction” (roughly lines 994–1012); “User journey”
  (1020–1023); “Standalone compact endpoint” and “Output handling” (roughly 1436 onward).
- Observation: API clients may compact on a configured token threshold, request an explicit
  compaction, or call the standalone stateless endpoint. The returned compaction item carries key
  prior state in an opaque/non-human-interpretable form; callers must preserve and replay output
  items in order. Server-side automatic compaction retains added tool declarations, whereas the
  explicit-trigger flow requires the caller to supply certain tools again. The standalone endpoint
  returns a canonical next window that should not be pruned.
- Interpretation/limit: Compaction is an API context-window operation with sequencing requirements.
  It does not itself create an independently auditable project record, verify a summary, or provide
  Vanguard control over another application's conversation.

### OPS-4 — OpenAI API, “Conversation state”

- URL: <https://developers.openai.com/api/docs/guides/conversation-state>
- Publisher/date: OpenAI API documentation; no page publication/version date exposed; current page
  reviewed 2026-12-10.
- Type/status/trust: official API documentation; high trust for documented API state/retention.
- Locator: “OpenAI APIs for conversation state” (roughly lines 2277–2288); “Data retention for model
  responses” and “Managing the context window” (2730–2744).
- Observation: Responses API state can be chained by response ID or persisted in a durable
  Conversations object across sessions/devices/jobs; conversation items can include messages,
  tool calls and outputs. The same page separately defines a per-request context window and notes
  API response/conversation retention behavior.
- Interpretation/limit: Durable conversation storage is not the same as an unlimited effective
  context window: the model still receives a bounded request context. These API objects do not
  imply that Vanguard can read or rewrite Codex Desktop's stored chat history.

### OPS-5 — Anthropic Engineering, “Effective context engineering for AI agents”

- URL: <https://www.anthropic.com/research/effective-context-engineering-for-ai-agents>
- Publisher/date: Anthropic Engineering; 2025-09-29.
- Type/status/trust: official vendor engineering guidance; medium-high trust for reported design
  practice, not independent causal evidence.
- Locator: “Context retrieval and agentic search” (paragraphs around lines 83–92); “Compaction” and
  “Structured note-taking” (98–109); conclusion (127).
- Observation: The article recommends just-in-time retrieval using lightweight identifiers and
  tools rather than loading large corpora in advance. It describes compaction as a new context
  window seeded by a summary, warns that aggressive compaction can remove later-important details,
  and suggests starting with recall before tuning precision. It treats structured notes outside
  the active window as a separate technique.
- Interpretation/limit: Compaction, retrieval and durable notes solve different problems. A summary
  reduces active context; a note persists selected state; retrieval brings specific evidence back.
  None makes the selection step infallible. The article is experience-based guidance, not an
  evaluation showing an optimal token count or universal performance gain.

### OPS-6 — Claude Platform Docs, “Compaction”

- URL: <https://platform.claude.com/docs/en/build-with-claude/compaction>
- Publisher/date: Anthropic Claude Platform documentation; no page date exposed; current API page
  reviewed 2026-12-10 (feature identifier shown as `compact_20260112`).
- Type/status/trust: official API documentation; high trust for the described Messages API feature.
- Locator: “How compaction works” (roughly lines 211–219), configuration and trigger parameters
  (228–257), and custom summarization instructions (289–292).
- Observation: When enabled, the API triggers a model-written summary at the configured input-token
  threshold, creates a compaction block, continues with compacted context, and ignores earlier
  content blocks on following requests. A custom instruction completely replaces the default
  summary prompt.
- Interpretation/limit: Threshold-triggered compaction prevents a request from growing without bound;
  it does not prove that the summary preserved a required fact. Replacing the default summary prompt
  transfers additional responsibility to the API integrator. This describes Claude's API, not
  Vanguard or Codex Desktop.

### OPS-7 — Anthropic Engineering, “Effective harnesses for long-running agents”

- URL: <https://www.anthropic.com/research/effective-harnesses-for-long-running-agents>
- Publisher/date: Anthropic Engineering; 2025-11-26.
- Type/status/trust: vendor field report / design case; medium trust as a transferable pattern,
  not a controlled comparison.
- Locator: “Getting up to speed” (lines 97–103); “Agent failure modes and solutions,” feature list,
  progress notes and self-verification (roughly lines 122–145).
- Observation: The described workflow gives each fresh session a structured feature list and
  progress file, has it inspect recent Git changes, and asks it to verify the existing environment
  before continuing. It reports failure modes such as premature project completion and undocumented
  progress, with artifacts and explicit checks as mitigations.
- Interpretation/limit: This supports shift-style handoffs with inspectable project state rather
  than relying on a chat summary alone. It is a single vendor example; it does not show that a
  specific note schema or multi-agent approach is superior in general.

## Synthesis for the Vanguard boundary

The official sources distinguish three layers that should not be collapsed into “memory”:

1. **Compaction** shrinks active conversation context and carries a selected continuation state.
   It may be automatic, but its output can be opaque; it is not a source archive or correctness
   check.
2. **Durable state** stores the task objective, decisions, current file/Git state, checks, outcomes,
   provenance, and next action outside the model window. It lets a new worker start cleanly, but
   the controller must keep it current and validate it against actual files/evidence.
3. **Retrieval** loads the exact relevant excerpt/artifact back when needed. It lowers prompt
   clutter, but retrieval can miss a decisive passage or surface stale information; retain a route
   to the full source and show version/provenance.

Vanguard owns its project/run files, worker prompts it constructs, task checkpointing, selected
  local-memory items, and controller checks. It can therefore make each Vanguard worker receive a
  bounded task packet plus verified state/evidence pointers, and make the next worker reread selected
  artifacts rather than inherit a full transcript. It can also tell an external Codex worker to
  record a short evidence-linked progress handoff. It cannot guarantee what private history or
  compaction Codex Desktop's own client sends unless that client exposes a documented control/API;
  OpenAI API compaction docs and the Codex CLI architecture article do not establish such an
  integration surface for Vanguard.

Therefore, a context-health policy should not declare “safe” based only on token count or message
count. It should be evaluated on concrete errors: determine whether the correct evidence was in the
actual assembled request, whether a conflicting/stale fact was included, whether compaction dropped
something needed, and whether a focused, evidence-preserving replay changes the decision. Keep source
artifacts recoverable and verify handoff contents against authoritative task state. This is a
testable project behavior; eliminating context rot across every Codex client and model is not.

## Cross-source recommendation

For Vanguard, treat active context as a per-step cache assembled from controller-owned state:
current task/criteria first, current verified state and unresolved items next, evidence pointers
with narrow retrieved excerpts on demand, and only the recent tool output needed for the next
decision. After a meaningful milestone or repeated non-progress, checkpoint facts/decisions with
provenance and an executable next action, then create a fresh worker context. Keep the full log and
original artifacts outside the prompt. Any compaction or retrieved summary remains subordinate to
the versioned spec, current files and independent acceptance evidence.
