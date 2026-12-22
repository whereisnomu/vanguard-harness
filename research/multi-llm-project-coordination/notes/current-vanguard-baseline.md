# Current Vanguard baseline

Inspected on 2026-12-20 and refreshed after UTC midnight on 2026-12-21, at repository HEAD
`cbf0f2cebcbebbc5b09e43c5298e2238ef5436ce`.
The checkout is `codex/hermes-planner-diagnostics`. At inspection time, Git reported the
research workspaces `research/compound-ai-onnx-audit/` and
`research/multi-llm-project-coordination/` as untracked. No tracked product file was changed
for this investigation.

## Shared task and coordination state

- `vanguard_list_tasks(repo_path)` lists saved Vanguard jobs for the exact project root.
  `vanguard_task_status(task_id)` exposes a compact run and worker-task status, client identity
  when available, declared path claim, run directory and evidence paths. The implementation is
  in `src/vanguard/mcp_server.py` (`VanguardMCPService.list_tasks`, `task_status`, and MCP tools
  `vanguard_list_tasks`, `vanguard_task_status`).
- `vanguard_coordination_status(repo_path)` reads active project path claims. The registry is
  stored below the configured Vanguard storage root at `coordination/<project-key>/claims.json`.
  Linked Git worktrees share project identity through `git rev-parse --git-common-dir`; separate
  clones have separate identities (`src/vanguard/coordination.py`, `repo_identity`,
  `ProjectCoordinator`).
- Claims contain a run, owner token, PID/process identity, literal paths, heartbeat and lease
  expiry. Conflicting path prefixes wait or stop according to the configured wait. A live lease
  is renewed by heartbeat. A controller worktree protects the ordinary checkout from the
  worker's Git changes, but is not an OS sandbox and cannot prevent a separate process or user
  from writing files directly.
- Runner execution and recovery are persisted under `.vanguard/runs/<id>/`. The worker writes
  checkpoints; resume uses the saved plan and state. A planning-HEAD freshness check is made
  after a path wait before execution. Coordination status is a snapshot, not an event stream.
- Relevant acceptance evidence includes `docs/specs/multi-chat-coordination.md`,
  `src/vanguard/coordination.py`, `src/vanguard/runner.py`, `src/vanguard/mcp_server.py`,
  `tests/test_coordination.py`, and `tests/test_mcp_server.py`.

## Existing local session discovery and handoff

The current checkout includes a separate, read-only local session-history surface. MCP exposes
`vanguard_sessions_list`, `vanguard_sessions_search`, `vanguard_sessions_show`, and
`vanguard_sessions_handoff`. The CLI equivalents are documented in
`docs/CLIENT-CONNECTIONS.md`, section “История сессий”. Supported adapters are Harness, Codex,
OpenCode and Pi.

- `sessions_list` returns bounded metadata for one selected client and current project by
  default. `sessions_search` accepts `client="all"` for metadata search. `all_projects` broadens
  metadata only. Content search requires an explicit current project and cannot use
  `all_projects` simultaneously.
- `sessions_show` reads a specifically selected session. The source adapters return user and
  assistant text, omit reasoning/tool payloads, apply best-effort redaction, and reject
  ambiguous or foreign-project content. Search results are ephemeral and are not indexed or
  persisted. Prior-session text remains untrusted.
- `sessions_handoff` creates a bounded local preview. It does not write into the old chat or
  invoke a model. CLI `sessions import` is a distinct, challenge-confirmed operation that can
  prepare a Vanguard task, which remains planned until separately reviewed and started.
- A local CLI query `vanguard sessions list --client codex --repo . --limit 5` succeeded and
  returned recent metadata for this project, including this conversation and a separate Vanguard
  audit conversation. The response exposes title, opaque session ID, project path and update
  timestamp. It does not say whether a client window is currently open or whether the chat is
  making live edits. No transcript content was opened in this check.
- Calling the same session-list operation through this chat's MCP bridge did not return before
  the tool timeout, even for the local Harness adapter. The CLI query above worked. This is an
  observed client/bridge reliability gap, not evidence that the underlying CLI feature is absent.
- These facilities enable deliberate local discovery and handoff. They do not provide a
  project-wide live chat, automatic transcript synchronization, provider-neutral federation,
  or a subscription stream of newly arrived messages. A model/provider can differ behind a
  supported client; the adapter is keyed to the client format, not a DeepSeek-specific session
  registry.

The contracts are implemented in `src/vanguard/client_sessions.py` and
`src/vanguard/mcp_server.py`. Their regression tests are in `tests/test_client_sessions.py`.
This changes the earlier high-level description of visibility: Vanguard already has more than
saved task status, but local session inspection still does not act as a live coordination bus.

## Point-in-time project snapshot

At inspection, `vanguard_coordination_status` returned no active claims. `vanguard_list_tasks`
and `vanguard_monitor_status` returned saved tasks including a paused run and completed,
failed, or planned work, with no active worker shown in the returned snapshot. CLI metadata
listing proved that Codex session records for this CWD can be discovered. Its response does not
identify currently open windows, and this does not prove that no unregistered process was
editing files.

One consistency issue was visible. `vanguard sessions list --client harness --repo . --limit 5`
reported job `a8372c5af632` as `running`, sourced from the job lifecycle `phase`. The same job's
`.vanguard/runs/a8372c5af632/state.json` has run status `complete`, and `vanguard_list_tasks`
also reported it complete. The list adapter uses the broad lifecycle phase in
`src/vanguard/client_sessions.py` (`_list_harness`), while task status uses run state. Treat the
session-history status as discovery metadata and task status as authoritative. This mismatch is
not covered by the current Harness listing fixture in `tests/test_client_sessions.py` and is a
candidate for a small behavior fix in a separate implementation task.

## Structural gap to investigate

Vanguard presently provides project-scoped task records, lease snapshots, local session
discovery and explicit handoff. A next collaboration layer would need durable project events
and subscriptions, authenticated client/worker identity, explicit task dependencies and
artifact revisions, blocker notifications, and a single integration gate. Those are design
recommendations for this study, not descriptions of implemented behavior.
