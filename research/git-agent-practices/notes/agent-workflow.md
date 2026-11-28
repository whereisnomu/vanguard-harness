# Agent workflow

Sources: [S-015]–[S-018].

The agent-specific evidence converges on a small, inspectable loop:

1. Read the repository map and applicable instructions.
2. Freeze one bounded objective, non-goals, literal writable paths, dependencies and checks.
3. Create one task branch/worktree and let the worker edit only its declared paths.
4. Save checkpoints with branch/worktree, observed OIDs, progress, checks, limitations and next
   action. A checkpoint is continuity evidence, not acceptance evidence.
5. Let the controller independently rerun checks, inspect the diff and integrate the exact task
   commit in a dedicated integration worktree.
6. Pause on scope changes, conflicts, unknown external effects or evidence disagreement.
7. Require a separate authorization gate for commit, push, deployment, credentials or other
   external side effects.

The sources do not justify "more agents" as a universal improvement. They justify explicit
ownership, progressive disclosure, durable artifacts, independent verification and human control
at side-effect boundaries.
