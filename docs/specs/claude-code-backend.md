# Claude Agent SDK backend contract

The Claude profile is opt-in. The profile supplies the model, timeout and name of the
API-key environment variable. The adapter reads the key at invocation and uses a
temporary Claude config directory, bare mode and per-call SDK environment. The SDK merges its
environment with the host's. The adapter disables known alternate authentication and
provider routes. Running the SDK on a trusted host with trusted managed settings and
executables is a runtime prerequisite.

## Integration seams

- `ClaudeClient(cwd, api_key_env, model=None, timeout=300).complete(messages, tools=None)`
  implements the planner protocol used by `cli.planner_for` and MCP preparation.
- `ClaudeWorker(api_key_env, model=None, timeout=900)(task, directory, context)`
  implements the worker callable used by `cli.worker_for` and `Orchestrator.perform`.
  It uses the existing task prompt and the current attempt's worktree and checks.
- Profile registration and saved selection belong in `profiles.py`, configuration
  and `cli.py`. Resume reconstructs the adapter through the existing worker factory.
  It starts a fresh SDK query for each attempt.
- The adapter enforces its query timeout. `control_plane.py` can record the effective
  worker timeout in the run envelope. Planner usage is returned alongside the assistant
  message. Worker results carry numeric usage and safe evidence fields for the CLI report.
  SDK cost is an estimate and stays separate from reported cost in the dispatch ledger.
  The existing worker callable permits these routes without edits to the runner.

## Acceptance

- Fake SDK queries produce planner and worker results from a successful terminal
  `ResultMessage`. Missing or failed results, SDK exceptions and timeouts produce fixed
  diagnostics. The iterator is closed on exit.
- A missing key, missing SDK or unsupported permission configuration stops before a query.
  SDK configuration disables filesystem settings sources, MCP discovery and plugins.
  Planner tools are Read, Glob and Grep. Worker Write, Edit and Bash use explicit ask rules
  and the streaming `can_use_tool` callback. This also covers Bash commands Claude Code would
  otherwise auto-approve as read-only.
- A write must match a literal task path or declared directory prefix. Traversal,
  symlinks, reparse points and Git metadata are denied. Bash accepts a narrowly parsed
  command matching an approved check or `git diff --check`. The controller independently
  verifies the final diff and reruns acceptance.
- Usage exposes allowlisted numeric counters and estimated cost. Raw SDK messages,
  session IDs, prompts, tool inputs and exception text stay out of metadata.

## Runtime boundaries and evidence

This task uses an offline fake SDK. Native tool input, Windows Bash, CLI discovery,
host-managed settings and cancellation of subprocess descendants need live verification
before relying on the backend. A worktree and tool policy do not enforce an OS sandbox.
An approved check executes trusted project code with the process's authority.

- C-002 and S-003 support one-shot queries and the result-message contract.
- C-004 through C-006 and S-003 support explicit tool availability, callback enforcement,
  empty settings sources on SDK 0.1.60 or later and strict empty MCP configuration.
  SDK 0.1.60 forwards strict MCP mode and the empty server map through `extra_args`.
  The Claude Code executable must support these flags and bare mode. An incompatible
  executable's startup failure surfaces as a safe SDK query error.
- C-007 and C-008 explain the inherited environment and API-key route.
- C-009 through C-011 document the Vanguard seams and worktree limits.

[Claims](../../research/claude-code-vanguard/claims.jsonl) ·
[Sources](../../research/claude-code-vanguard/sources.jsonl) ·
[Synthesis](../../research/claude-code-vanguard/synthesis.md)

[SDK 0.1.60 CLI transport](https://github.com/anthropics/claude-agent-sdk-python/blob/v0.1.60/src/claude_agent_sdk/_internal/transport/subprocess_cli.py) ·
[Claude Code bare mode](https://code.claude.com/docs/en/headless#run-in-bare-mode) ·
[SDK permission order](https://code.claude.com/docs/en/agent-sdk/permissions#how-permissions-are-evaluated)
