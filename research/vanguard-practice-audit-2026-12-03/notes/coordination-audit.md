# Coordination audit

## Verified behavior

- The documented contract coordinates Codex/Hermes work only when it goes through the Vanguard controller. Disjoint literal `paths` can run in parallel; intersecting paths wait; each run uses its own integration/worktree; the registry is local to one Vanguard installation. (`docs/specs/multi-chat-coordination.md:7-18,31-40`.)
- The implementation is run-scoped. `ProjectCoordinator` derives a registry from the resolved Git repo and stores claims with `run_id`, `run_dir`, `paths`, PID, heartbeat and expiry; `active_claims()` prunes expired claims. (`src/vanguard/coordination.py:159-178,180-213,224-254`.) The runner claims the union of plan paths and writes waiting/active/released status for that run. (`src/vanguard/runner.py:148-198`.)
- MCP status returns Git state plus active claims; `list_tasks()` enumerates saved Vanguard lifecycle manifests for the repo. (`src/vanguard/mcp_server.py:40-78`.) The MCP catalog has project/task/coordination tools, with no Codex-thread inventory or messaging tool. (`src/vanguard/mcp_server.py:275-287`; `tests/test_mcp_server.py:39-56`.)
- Tests establish parallel disjoint claims, overlap rejection/queueing, lease expiry and owner-only release. (`tests/test_coordination.py:14-58,72-98`.)

## Current observation and interpretation

The Codex app listed two active threads with this repository path, while Vanguard returned no active task leases. The current contract does not promise to discover every app thread: an app thread is not a Vanguard run unless its work is registered through the controller. This is an explicit integration boundary, not evidence that the lease algorithm is broken. It is still an observability gap when chats do direct research or edit the repository outside a Vanguard run. The spec itself cautions that leases are local coordination guards, not an OS sandbox, and independent Harness checkouts need a shared registry to coordinate (`docs/specs/multi-chat-coordination.md:37-40`).

At the app layer, the current coordinator sent user-authorized follow-up messages to both active chats with verified scope/status, flagged the dirty checkout and possible path overlap, and asked them to confirm their base OID and literal paths. One peer acknowledged the learning-loop finding and explicitly kept it outside M6 code scope; the other is preparing a clean-worktree Vanguard plan but has not supplied exact ownership evidence. This connects the conversations but does not create a durable Vanguard lease or prove shared files are conflict-free.

## Linked-worktree boundary

- `VanguardMCPService._git_root()` returns `git rev-parse --show-toplevel`, the individual worktree root (`src/vanguard/mcp_server.py:346-352`). `_repo_key()` hashes `Path(repo).resolve()` (`src/vanguard/coordination.py:77`), and `ProjectCoordinator` uses that key in `storage_root/coordination/<key>/claims.json` (`src/vanguard/coordination.py:159-166`). Therefore, linked worktrees in one common Git directory resolve to different registry keys unless a shared identity/registry is supplied.
- This session verified that `vanguard-harness` and `vanguard-harness-outcomes-2026` have the same absolute Git common directory but different `--show-toplevel` values. MCP status returned no claims for either root. The M6 run under the second root is `failed`, not active; its Codex thread continued work in the integration worktree and has since committed a `runner.py` optimization at `91a5ca9c1211f221d58ee5f571a5586fc6a1937a`. This does **not** prove an active lease was hidden at the exact observation time. It does show that the coordination key follows worktree path while the chat and common Git repository span multiple worktrees.
- `.vanguard/runs/m6-measure-controller-01/state.json` contains run `2701988902a2`, but `vanguard_list_tasks()` for that root returned an empty list. `list_tasks()` enumerates saved job lifecycle manifests; this experiment is not represented by that standard listing. The M6 task scope assigns `src/vanguard/runner.py`; a different saved plan also declares that path, so the active Claude Code thread was warned before it launches overlapping work.

## Narrow next increment

First, make controller leases share identity across linked worktrees in the same Git common directory while keeping separate clones isolated. Then add an opt-in client-work registration seam: a client supplies a stable opaque thread reference, repository identity, base OID, declared write paths, and read-only/writing mode; Vanguard surfaces the registration in project status and can compare it with planned run paths. Do not infer activity from a chat title, and do not treat registration as an OS sandbox. The Codex-side caller must renew/release the lease; stale registrations need bounded expiry and owner-bound release, matching existing run lease rules.

**Acceptance check:** create two linked worktrees from one repository and confirm a claim acquired from one is visible from the other; overlapping paths conflict, disjoint paths can run, expired claims are pruned, and a different owner cannot release the claim. Confirm an independent clone remains isolated. For the later thread-registration seam, verify the Codex client can provide stable identity and heartbeat/release lifecycle before implementation; otherwise keep the explicit message bridge and do not implement a misleading lease.

**Limit:** this is a design proposal, not a measured productivity gain. Current observations show a missing link, not proof that additional registration will reduce defects or time.
