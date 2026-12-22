# Official Claude Code interface, configuration, and authentication

Accessed 2026-12-03. Claims use the cited living Anthropic documentation; they were not verified with an installed CLI or live account.

## Product scope

This note concerns Anthropic's official Claude Code and Agent SDK. The community project Alishahryar1/free-claude-code in research/free-claude-code-vanguard/ is separate and excluded.

## CLI and SDK options

Anthropic documents claude -p as a headless single-prompt interface. The CLI can emit JSON including result, session_id, and metadata, and supports sessions/resume and controls for tools and permissions ([headless mode](https://code.claude.com/docs/en/headless), [CLI reference](https://code.claude.com/docs/en/cli-reference)). That is a viable subprocess fallback.

Anthropic positions the Agent SDK for embedding Claude Code's agent loop into applications. In Python, query() yields typed messages and is a one-task interface by default; ClaudeSDKClient supports continuous conversations. SDK packages bundle a native Claude Code binary on most supported installs, with platform/source-distribution exceptions ([overview](https://code.claude.com/docs/en/agent-sdk/overview), [quickstart](https://code.claude.com/docs/en/agent-sdk/quickstart), [Python SDK](https://code.claude.com/docs/en/agent-sdk/python)).

**Design inference:** Vanguard is Python and dispatches discrete planner/worker tasks, so implement query() behind optional imports. Keep CLI -p as a fallback. Do not install the optional package automatically. The documented behavior of setting_sources=[] requires Python SDK newer than 0.1.59; require at least 0.1.60.

## Permissions and project configuration

The Python SDK exposes available tools, allowed_tools, disallowed_tools, permission_mode, can_use_tool, setting_sources, strict_mcp_config, cwd, max_turns, and max_budget_usd. allowed_tools auto-approves calls and does not define the available tool set. A callback is not invoked for calls already approved by an allow rule or permission mode. Leave callback-gated tools out of allowed_tools.

The SDK defaults to user, project, and local filesystem settings. setting_sources=[] disables those sources in supported SDK versions; loading project CLAUDE.md requires including the project source. strict_mcp_config=True with an empty MCP configuration ignores project .mcp.json, user settings, plugin MCP and connectors. Anthropic notes endpoint-managed policy may still apply.

Vanguard should expose only Read/Glob/Grep for planning. A worker can expose file tools and a callback must validate declared write paths. If Bash is exposed, the callback should admit only task-provided acceptance commands and reject all else. A Git worktree does not sandbox a process from the operating system; the outer Vanguard controller remains responsible for checks, Git, and integration.

## Authentication and cost

The Agent SDK quickstart says API-key authentication is passed through the environment and supports specified cloud providers. It says third-party products must not offer claude.ai login or subscription rate limits absent approval; use API-key auth methods instead. The legal/compliance page separately says product integrations must run Claude Code as published and usage must be authenticated and billed directly to each end user under the applicable Anthropic/provider agreement ([quickstart](https://code.claude.com/docs/en/agent-sdk/quickstart), [legal and compliance](https://code.claude.com/docs/en/legal-and-compliance)).

**Implementation choice:** require a configured direct API-key environment variable by default; do not inspect, copy, forward, or log Claude.ai subscription OAuth. Report configured/not configured only. ClaudeAgentOptions.env merges onto the inherited process environment, so an env mapping is not a full environment scrub. A run-specific CLAUDE_CONFIG_DIR can isolate standard user settings/session history/plugins; treat it as sensitive session storage and clean only its exact temporary directory.

SDK result cost is a client-side estimate, not the final bill, and can exceed the configured budget threshold slightly.

## Unverified items

- No SDK package or Claude Code binary was installed.
- No authentication was inspected and no model request was made.
- No live provider billing, permission callback, Windows shell/tool behavior, or resumable session was exercised.
