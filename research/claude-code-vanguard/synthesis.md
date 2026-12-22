# Claude Code in Vanguard: research synthesis

**Status:** source review and offline integration handoff. **Accessed:** 2026-12-03.

## Recommendation

Implement an opt-in Vanguard profile backed by Anthropic's official Python Claude Agent SDK. Use query() for Vanguard's one-off planner and worker calls. Anthropic documents claude -p with JSON output as a supported headless alternative, but the SDK provides a typed result interface and permission/settings/MCP controls that fit this Python harness more directly. This is an architectural inference from the official API and local adapter seams, not evidence that the SDK has been live-tested.

## Supported by primary documentation

- CLI headless mode supports -p, JSON output, tool/permission flags, and session resume: [headless mode](https://code.claude.com/docs/en/headless), [CLI reference](https://code.claude.com/docs/en/cli-reference).
- The Python SDK offers async one-shot query(), typed result messages with status/cost/usage/session metadata, and a custom tool permission callback: [Python Agent SDK](https://code.claude.com/docs/en/agent-sdk/python).
- allowed_tools auto-approves but does not restrict availability and bypasses the callback for approved calls; use tools to set the available set and leave callback-gated tools out of allowed_tools.
- setting_sources=[] prevents loading user/project/local settings in supported SDK versions; strict_mcp_config=True with {} prevents project/user/plugin/connector MCP configuration. The optional dependency must be at least 0.1.60 for the empty-list behavior.
- SDK env merges with inherited environment. Use a configured environment variable for API key auth and never save the value. Run-specific CLAUDE_CONFIG_DIR can separate user settings/session history/plugins; do not mistake it for complete process environment sanitization.
- Official docs restrict third-party offering of Claude.ai login or subscription-rate-limit access without approval and state product usage is directly billed to each end user. Default to the user's own API key; do not relay subscription OAuth: [Agent SDK quickstart](https://code.claude.com/docs/en/agent-sdk/quickstart), [legal and compliance](https://code.claude.com/docs/en/legal-and-compliance).

## Local architecture fit

Vanguard has separate planner and worker protocols, profile dispatch, durable run evidence, and controller-owned Git/checks. The backend needs profile registration, a lazy SDK adapter, planner and worker routes, diagnostics, usage evidence, resume recognition, timeout handling, docs, and offline mock tests. Current profile dispatch is config-driven in the desktop/launcher.


## Transport decisions and their evidence

The gateway keeps Claude Code on the Anthropic Messages interface. FCC accepts
the request locally and maps a public model ID to its configured provider/model
target, with fallback governed by FCC. Vanguard supplies the original ID through
the Python SDK's `model` option in both entry points. The existing FCC review
records the upstream README and router as FCC S-001 and S-004, with routing and
fallback in FCC C-003. The one-shot SDK contract is Claude C-002 and S-003.
[FCC README](https://github.com/Alishahryar1/free-claude-code/blob/724c005548301fcc2b105dc0b74e192a668131a3/README.md) ·
[FCC model routing](https://github.com/Alishahryar1/free-claude-code/blob/724c005548301fcc2b105dc0b74e192a668131a3/src/free_claude_code/application/routing.py) ·
[Python Agent SDK](https://code.claude.com/docs/en/agent-sdk/python)

The FCC API contract used for discovery is `GET /v1/models?view=messages`, with
model IDs and display names from the Messages catalog. FCC documents optional
proxy Bearer authentication in its README (FCC S-001 and C-004). Claude Code
uses the base origin and the auth-token environment setting for gateway requests.
Vanguard defaults to `http://127.0.0.1:8082`, supplies the configured FCC token
to the SDK via `ANTHROPIC_AUTH_TOKEN` and uses the same token as an Authorization
Bearer header for discovery. The loopback-only origin, no redirects, limits and
output filtering are Vanguard controls. [FCC API source](https://github.com/Alishahryar1/free-claude-code/tree/724c005548301fcc2b105dc0b74e192a668131a3/src/free_claude_code/api) ·
[Claude Code gateway configuration](https://code.claude.com/docs/en/llm-gateway)

The separate `anthropic` profile uses the fixed direct Anthropic origin and
`ANTHROPIC_API_KEY`, following Claude C-008. The SDK environment overlay
(Claude C-007 and S-003) is the reason Vanguard explicitly blanks alternate
auth and provider variables. Profile validation, credential-free route
persistence and preservation of the legacy direct route on resume are Vanguard
decisions grounded in the local seams in Claude C-009 through C-011.
[SDK quickstart](https://code.claude.com/docs/en/agent-sdk/quickstart) ·
[Claude Code legal and compliance](https://code.claude.com/docs/en/legal-and-compliance)

## Offline verification

The fake SDK captures the model and environment passed by Vanguard. Local HTTP
fixtures verify discovery method, path, auth header, bounded rejection and safe
output. Profile tests exercise saved route validation and legacy resume.
These fixtures establish local adapter behavior. Running FCC, exercising the
Claude Code executable, authenticating to upstreams and verifying their privacy
or retention practices require separate evidence.

[Claude claims](claims.jsonl) · [Claude sources](sources.jsonl) ·
[Operator guide](../../docs/claude-code.md) · [Acceptance and handoff](../../docs/specs/claude-code-backend.md)

## Constraints

- Optional package is not installed automatically; do not inspect auth or make a model request as part of this implementation.
- A Git worktree isolates Git state, not OS files, network, or process authority. A worker permission callback is not a host security sandbox.
- Preserve the existing dirty checkout. The baseline is 79b339c02728900522a148016dbed41fc5254447; build in a separate clean Vanguard worktree and record its literal path/OID.
- Research validation checks provenance links only; it is not a live SDK compatibility or legal approval test.

## Open items

- Callback input schemas for Edit/Write/Bash and Windows shell behavior cannot be confirmed without installing the SDK; keep these limits explicit and mock documented fields.
- The worker Bash policy should allow only task-provided acceptance commands and reject all other shell requests.
