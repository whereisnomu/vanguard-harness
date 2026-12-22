# Vanguard integration seam audit

Baseline: 79b339c02728900522a148016dbed41fc5254447 on branch codex/hermes-live-gateway-fix. Local citations use that revision in sources.jsonl.

## Observed seams

- src/vanguard/agents.py: Hermes/Codex worker callables and planner clients show the adapter contracts; messages_for defines task policy and declared paths.
- src/vanguard/profiles.py: resolve_profile returns the configured profile; saved_selection limits which backends can be recovered for resume.
- src/vanguard/cli.py: planner_for and worker_for dispatch by backend; doctor and usage_report need Claude handling.
- src/vanguard/mcp_server.py: prepare_task resolves and authorizes a profile before constructing the planner. Claude must not invoke Codex-only account authorization.
- src/vanguard/launcher.py and desktop.py: profile choices come from configuration; the Codex connect action must not be presented as Claude login.
- src/vanguard/runner.py: a dirty target is rejected; the controller provisions task worktrees, runs exact checks, and owns commits/integration.
- src/vanguard/control_plane.py: default worker timeout policy currently special-cases Codex and Hermes.
- harness.toml configures existing profiles; pyproject.toml has optional dependency groups; docs/GIT-FOR-AGENTS.md requires literal path ownership and states that worktrees are not a security sandbox.

## Minimal implementation proposal

1. Add an optional claude-agent-sdk dependency group, with no automatic install.
2. Add a profile backend named claude, configurable API-key environment variable, model, timeout, turn limit, and cost estimate ceiling.
3. Add a lazy optional import and shared SDK runner. Use one-shot query() for planner and worker; parse only terminal ResultMessage; preserve sanitized status/model/turn/session/cost metadata without transcript or key.
4. Planner: read/search tools only, plan permission mode, no filesystem setting sources, no project MCP, bounded turns/cost.
5. Worker: task worktree cwd, no implicit project settings/MCP/plugins, bounded turns/cost, callback for literal declared write paths and exact supplied checks; do not auto-approve callback-gated tools.
6. Extend profile resume, CLI/MCP routing, doctor, usage report, and timeout/evidence records. Document direct user billing/auth, no implicit install/live call, and non-sandbox limitations.
7. Offline tests mock the SDK boundary for missing dependency/key, planner output, worker result/error, permission policy and profile/diagnostic routing.

## Working-tree constraints

The source checkout has unrelated user changes, including src/vanguard/agents.py and src/vanguard/learning.py. No code changes should be made in that dirty tree. Implementation will run in a clean worktree based exactly on the recorded HEAD. Re-check literal path ownership and Git status before any later copy/integration into the user checkout.
