# Multi-client project coordination

## Goal

Independent Vanguard clients working on the same Git project can see work in progress, reserve overlapping paths safely and resume from durable evidence. Single-worker execution remains the default.

## Contract

- Linked worktrees and different Vanguard installations using this version share project leases through the Git common directory. Separate clones remain isolated.
- A project view exposes run and task status, dependencies, declared paths, base revision, worker configuration, active lease owners and merge evidence locations.
- A paginated project event feed reconnects using a cursor. It reads complete records and exposes an allowlist of fields without prompts, tool arguments or error text.
- A completed saved run takes precedence over a stale job lifecycle. A running job without a live worker is reported as interrupted.
- Integration rechecks combined candidates and previously merged tasks. Overlap waits or blocks. External edits in declared paths and changed base revisions stop integration.
- Completed independent runs sharing the current base can be combined in a new detached worktree. Every included task and integration check is rerun after each merge. The user checkout remains unchanged.
- Deterministic local scenarios exercise disjoint paths, overlap, dependencies, semantic failures and external edits. They do not measure model quality.

## Boundaries

The shared state is local to one Git common directory. Stop older Vanguard clients before upgrading all participants, because older versions use a separate registry. Worktrees are not a security sandbox. Uncoordinated editors can still change files. Remote multi-machine coordination and automatic semantic conflict resolution are outside this version.

Cross-run integration currently requires native checks with the isolated environment and the default quality policy. Runs with custom quality or container policies require the original controller. Integration artifacts remain available for inspection in the Git common directory under `vanguard/integrations`. No command here updates the user's branch, pushes or publishes changes.
