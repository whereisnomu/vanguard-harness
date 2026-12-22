# Protocol and SDK primitives for cross-client agent work

Search batch performed 2026-12-20. This note covers official protocol/SDK contracts only. It does not establish that any design improves coding quality or throughput.

## Search record

Queries used

- `official A2A protocol specification agent card task artifacts context id JSON-RPC`
- `site:a2a-protocol.org/latest/specification/ A2A task lifecycle agent card artifacts`
- `site:modelcontextprotocol.io/specification/2026-07-28 Model Context Protocol tasks extension`
- `site:openai.github.io/openai-agents-python handoffs sessions tracing official`
- `site:docs.langchain.com/oss/python/langgraph persistence checkpoints thread_id official`
- `official Agent Communication Protocol ACP IBM BeeAI 2025 agent tasks context state docs`

## Sources reviewed

| ID | Source and status | URL | Exact locators reviewed |
|---|---|---|---|
| P-01 | A2A Protocol Specification v1.0.1, official standard, latest release listed as 2026-05-26 with GitHub release on 2026-05-28. Accessed 2026-12-20. | [Specification v1.0.1](https://a2a-protocol.org/v1.0.1/specification/) | §§3.1.5–3.1.7 task cancel/subscribe/push; §3.3.3 asynchronous processing; §3.4 context/task identifiers; §4 data model and Agent Card; §8.4 card signing; §13 security considerations. |
| P-02 | A2A Project release history, official repository. Accessed 2026-12-20. | [A2A releases](https://github.com/a2aproject/A2A/releases) | v1.0.0 entry dated 2026-03-12; v1.0.1 entry dated 2026-05-26 and release event 2026-05-28. |
| P-03 | Model Context Protocol specification `2026-07-28`, official protocol specification. Accessed 2026-12-20. | [MCP base protocol overview](https://modelcontextprotocol.io/specification/2026-07-28/basic) | Overview; per-request protocol fields at lines 221–247, especially required protocol version/capabilities and the warning that `clientInfo` and `serverInfo` are self-reported and not security identities. |
| P-04 | MCP Tasks extension for `2026-07-28`, official extension specification marked **Draft** on its specification page. Accessed 2026-12-20. | [MCP Tasks extension](https://tasks.extensions.modelcontextprotocol.io/specification/2026-07-28/tasks) | Extension scope and task shape; capability negotiation; task status notifications and subscriptions; lines 448–451 on unsupported progress/message notifications; security considerations at §Security Considerations, including task-ID entropy, auth on every request and absence of `tasks/list`. |
| P-05 | LangGraph OSS Python documentation, rolling official docs; page publication date is not stated. Accessed 2026-12-20. | [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence) | Persistence overview; checkpointer versus store table; `thread_id`; `InMemorySaver` restart limitation; retention note. |
| P-06 | OpenAI Agents SDK official Python documentation, rolling docs; page publication date is not stated. Accessed 2026-12-20. | [Multi-agent orchestration](https://openai.github.io/openai-agents-python/multi_agent/) | Core SDK patterns, agents-as-tools and handoffs, orchestration by code, parallel independent tasks. Supporting pages: [handoff input filters](https://openai.github.io/openai-agents-python/handoffs/) §§Input filters and guardrails; [sessions](https://openai.github.io/openai-agents-python/sessions/) §§Resuming interrupted runs and Missing tool results after cancellation. |
| P-07 | IBM BeeAI Agent Communication Protocol repository, official source, archived/read-only since 2025-08-27. Accessed 2026-12-20. | [ACP repository](https://github.com/i-am-bee/ACP) | README status notice says ACP is now part of A2A under the Linux Foundation; archived repository metadata. |

## Findings tied to locators

### A2A addresses peer-agent communication

The v1 protocol supplies agent discovery via Agent Cards, supported skills and interfaces, task and context IDs, messages, artifacts, authentication declarations, and protocol operations. A task may run asynchronously. A client can poll, subscribe to a streaming task, or receive push notifications when the advertised capability is supported (P-01 §§3.1, 3.3–3.5, 4, 8, 13). Task and artifact status can therefore form a useful cross-provider coordination envelope.

The task lifecycle guide says `contextId` groups related tasks/messages and that `taskId` identifies a stateful work item. Importantly, its “Tracking Artifact Mutation” section says the client should track artifact versions and acceptance, and that artifact-version linkage is outside the A2A protocol. A2A does not define project-file ownership, Git worktrees, path leases, merge acceptance, or a project-wide source of truth. Those responsibilities must remain in a controller or another explicit application service (P-01 §§3.4, 4; [Life of a Task, “Tracking Artifact Mutation”](https://a2a-protocol.org/latest/topics/life-of-a-task/#tracking-artifact-mutation)).

Trust remains an application concern. Agent Cards can declare auth schemes and optional signatures. The spec recommends signature verification and secure key retrieval, but a client still needs an appropriate trust store and authorization policy. Capability or provider labels are not themselves proof of identity. Task access errors distinguish an unknown task from one that is not accessible (P-01 §§4.5, 8.4, 13).

### MCP connects a host/client to tools, resources and tasks

The current MCP base spec is versioned `2026-07-28`. It requires per-request protocol-version and capability metadata, and says a server must not rely on capabilities the client did not declare. `clientInfo` and `serverInfo` are self-reported diagnostic data, not verified security identities (P-03, Basic Protocol overview and per-request protocol fields). This is a useful client/server integration seam for exposing Vanguard operations to several host clients, but MCP is not by itself a peer-agent team coordinator.

The separate Tasks extension lets a server materialize a request as a durable task handle, then answer `tasks/get`, `tasks/update` or `tasks/cancel`. Clients opt in per request and the server chooses whether to return the task form. Task-status notification requires a subscription. The extension page is marked Draft, so adoption needs explicit version and compatibility handling (P-04, overview, capability negotiation and task-status notifications).

The new task extension deliberately has no `tasks/list` method. Its security rationale is to avoid exposing one caller’s task IDs to another. It requires adequate task-ID entropy when IDs act as bearer tokens and authentication/authorization on each task request. The specification also says general progress and message notifications are not supported for tasks. Therefore a second client cannot discover or subscribe to another caller’s jobs merely by using generic MCP Tasks. A project-scoped application endpoint would need to define its own actor identity, visibility rules, authorized task listing and subscription contract (P-04, Task Status Notifications and Security Considerations).

### Framework SDKs show useful state patterns, with narrower scope

LangGraph distinguishes thread checkpoint state from an application-defined Store that can persist cross-thread data. A stable `thread_id` selects a checkpoint. This suggests separating per-agent conversational state from shared, explicitly modeled project facts or events. Its in-memory saver is lost on process restart, so durable storage is necessary for recovery beyond a live process (P-05, Persistence overview and Checkpointer vs. store table). The Store is an API primitive, not a team protocol. The application still decides ownership, concurrency control, transaction rules and which data each agent may read or write.

OpenAI Agents SDK documents two orchestration choices. `Agent.as_tool()` keeps a manager in control, while a handoff makes a specialist the active agent within the run. A handoff does not automatically return control to the previous agent, and handoffs remain within a single run (P-06, Multi-agent patterns; Handoffs, “Handoffs stay within a single run”). For multiple independent tasks, the docs point to code-level parallel execution. This is local SDK composition and gives no cross-client shared project queue by itself.

Sessions can persist conversation history across turns, including through a shared Redis session backend. The docs caution that another run should not start against the same session while an approval-interrupted run is still active. After cancellation or timeout, tool calls/results can be missing from history, so retrying side effects may require idempotency keys or manual reconciliation (P-06, Sessions, “Resuming interrupted runs” and “Missing tool results after cancellation”). Handoff input filters can control what history is forwarded, while the receiving model provider becomes a recipient of any forwarded context (P-06, Handoffs, “Input filters”). This supports a least-context design for collaboration summaries, rather than automatically sharing every chat transcript.

### Protocol status and adoption caution

IBM’s original BeeAI ACP repository is archived and its README says ACP is now part of A2A. ACP is relevant as an earlier example of a cross-framework communication protocol, but the archived standalone ACP should not be treated as the current independent standard (P-07). The current A2A release history identifies v1.0.1 as the latest listed release at the time checked (P-02).

## Protocol comparison

| Primitive | A2A | MCP + Tasks extension | SDK state patterns |
|---|---|---|---|
| Discovery | Agent Card describes identity, interface, skills and capabilities | Server discovery/capability negotiation; client/server identity strings are self-reported | Framework registration/configuration |
| Work unit | Stateful Task with status, messages, context and artifacts | Task handle wraps a request and its eventual result | Run/thread/session/checkpoint is framework-defined |
| Progress | Poll, stream, or optional webhook push | Poll `tasks/get`; task-status notification via subscription | Traces/streaming or graph state, depending on SDK |
| Durable context | Context IDs group conversation interactions; server policy defines retention | Extension task persistence is server-defined, with status/result TTL fields | LangGraph checkpoint per thread; Store can cross threads; OpenAI Session stores conversation items |
| Shared project state | Not defined | Not defined by the generic extension | Store/session may hold data, but app-specific policy is required |
| Auth/trust | Declared security schemes, OAuth options, optional signed cards, task access checks | Per-request capabilities; task auth and unguessable IDs; host applies the same trust model to input requests | App/runtime/provider configuration and filters |
| Git isolation and integration | Not defined | Not defined | Not defined |

## Implications for Vanguard design review

1. Keep the Vanguard controller and its project registry as the canonical coordination service. Protocol adapters can expose a worker’s capability or a durable task, but peer-agent wire protocols should not become the authority for repository ownership or integration.
2. Make cross-chat visibility explicit and project-scoped. Expose a minimum status projection such as task ID, client/agent identity from an authenticated registry, declared path ownership, state, heartbeat, blocker, checkpoint reference and evidence link. Do not equate protocol `clientInfo`, Agent Card descriptions or a model name with authenticated identity.
3. Use task events/subscriptions for updates, while retaining a durable state query and event/checkpoint record. Streaming alone does not establish long-term observability or recovery.
4. Share validated summaries and artifacts by default. Share raw conversation history only by explicit policy, because SDK handoffs can forward history and nested summaries do not redact sensitive data.
5. Preserve controller-side conflict checks, approval gates, worktree ownership, acceptance checks and semantic merge review. A2A/MCP task or artifact completion is not equivalent to a verified Git merge.
6. Version adapters. MCP Tasks `2026-07-28` is a Draft extension and incompatible with the earlier experimental Tasks API noted in the official MCP release announcement. A2A has a stable v1 family but published v1.0.1 fixes after v1.0.0. Pin versions and test interop rather than treating “supports A2A/MCP” as sufficient evidence.

## Limits of this note

This is a protocol/SDK review, not a measured comparison. The documents describe available contract primitives and cautions, not productivity results. It does not assess real-world conformance of client implementations, provider data retention, or how a specific adapter behaves under task races. Those need an implementation audit and scenario tests before any design is accepted.
