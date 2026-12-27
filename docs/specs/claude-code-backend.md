# Claude Agent SDK backend contract

Hermes is the default. The opt-in `claude` and `anthropic` profiles share the Claude
Agent SDK backend. Both pass the original `model` or `--model` value to the planner
and worker. Profiles also specify the SDK timeout and credential environment variable name.

- `claude` selects `transport = "fcc"` and defaults to `http://127.0.0.1:8082`.
  `base_url` or `--base-url` must specify an HTTP(S) loopback origin with a root path,
  optional port and no userinfo, query or fragment. FCC routes Anthropic Messages
  using the original model ID. The optional credential is an FCC Bearer token read
  from `ANTHROPIC_AUTH_TOKEN` by default, configurable via `key_env` or `--key-env`.
- `anthropic` selects `transport = "direct"`, fixes the endpoint to
  `https://api.anthropic.com` and requires `ANTHROPIC_API_KEY`.
- `models --profile claude` reads one `GET /v1/models?view=messages` and returns
  safe `id` and `display_name` fields. It uses only the optional FCC Bearer token.
  The catalog has connection and read time limits, a 256 KiB response limit and a
  1,000-record limit. Redirects fail as HTTP errors. Direct profiles reject discovery.

The adapter reads credentials at invocation. It uses a temporary Claude config
directory, bare mode and disabled session persistence. Because the SDK overlays its
environment on the host's, the adapter blanks ambient variables outside a small
execution allowlist and disables known alternate authentication and provider routes.
The host, managed settings and executables must be trusted.

Claude profiles reject the reserved execution variable names `PATH`, `PATHEXT`,
`SYSTEMROOT`, `WINDIR`, `SYSTEMDRIVE`, `COMSPEC`, `TEMP`, `TMP`, `TMPDIR`,
`LANG`, and `LC_ALL` as `key_env` values regardless of case. Accepted names
retain their configured spelling.

## Integration seams

- `ClaudeClient(cwd, api_key_env, model=None, timeout=300).complete(messages, tools=None)`
  implements the planner protocol used by `cli.planner_for` and MCP preparation.
- `ClaudeWorker(api_key_env, model=None, timeout=900)(task, directory, context)`
  implements the worker callable used by `cli.worker_for` and `Orchestrator.perform`.
  It uses the existing task prompt and the current attempt's worktree and checks.
- Profile registration and saved selection belong in `profiles.py`, configuration
  and `cli.py`. Resume reconstructs the adapter through the existing worker factory.
  It validates the saved route and model, restores saved worker routes and starts
  a fresh SDK query for each attempt. Saved runtime contains profile and route
  configuration, including the credential variable name. Credential values are
  resolved from the current environment. A legacy Claude profile without
  `transport` resolves as direct, even when named `claude`. An unrecoverable
  selection requires an explicit `--profile`.
- The adapter enforces its query timeout. `control_plane.py` can record the effective
  worker timeout in the run envelope. Planner usage is returned alongside the assistant
  message. Worker results carry numeric usage and safe evidence fields for the CLI report.
  SDK cost is an estimate and stays separate from reported cost in the dispatch ledger.
  The existing worker callable permits these routes without edits to the runner.

## Acceptance

- Fake SDK queries produce planner and worker results from a successful terminal
  `ResultMessage`. Missing or failed results, SDK exceptions and timeouts produce fixed
  diagnostics. The iterator is closed on exit.
- A missing direct API key, missing SDK or unsupported permission configuration stops before a query.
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
- Profile and fake SDK tests cover opt-in routing, exact model forwarding, credential
  isolation, loopback validation, resume and the legacy direct route. HTTP fixtures
  cover the catalog request, safe output, and bounded failure paths.

## Runtime boundaries and evidence

This change was implemented directly with offline fixtures and no separate prototype.
Installation or launch of FCC or the SDK, live inference, subscription login, remote
FCC origins, upstream provider orchestration and deployment are outside this change.
Native tool input, Windows Bash, CLI discovery,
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

## Local handoff

Run `{python} -m pytest -q tests/test_backend_profiles.py tests/test_claude_profile.py tests/test_fcc_models.py`
and `git diff --check` in the worker worktree. The operator scenarios cover FCC catalog
lookup, FCC planner and worker with the same model ID, direct Anthropic and saved-route resume.
Offline results establish Vanguard request construction and validation. Live FCC, Claude Code
and upstream provider compatibility remain unverified.

The controller owns commits and integration under [Git for agents](../GIT-FOR-AGENTS.md).
In run evidence, record machine-readable Git snapshots before and after mutations, the
exact original base, task and final integration OIDs, literal writable and actual changed
paths, check argv, exit codes, logs and the human gate decision. Repeat the integration
checks at the final OID, including `git diff --check <base-oid> <final-oid>` with the
recorded OIDs passed as separate arguments. Use the designated worktrees for these operations.

[Claims](../../research/claude-code-vanguard/claims.jsonl) ·
[Sources](../../research/claude-code-vanguard/sources.jsonl) ·
[Synthesis](../../research/claude-code-vanguard/synthesis.md)

[SDK 0.1.60 CLI transport](https://github.com/anthropics/claude-agent-sdk-python/blob/v0.1.60/src/claude_agent_sdk/_internal/transport/subprocess_cli.py) ·
[Claude Code bare mode](https://code.claude.com/docs/en/headless#run-in-bare-mode) ·
[SDK permission order](https://code.claude.com/docs/en/agent-sdk/permissions#how-permissions-are-evaluated)
