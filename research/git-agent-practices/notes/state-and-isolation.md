# State and isolation

Sources: [S-001]–[S-008].

Git gives the controller the primitives it needs for an auditable state machine:

- `git status --porcelain=v2 -z --branch` is the machine-facing snapshot. It separates index,
  worktree, untracked/unmerged state and branch identity without human formatting ambiguity.
- `git diff`, `git diff --cached`, and `git diff --check` answer different questions and must not
  be collapsed into one "tests passed" signal.
- `git worktree add` provides one working copy per task, but refs and repository objects are shared.
  Unique branches and serialized shared-ref operations remain necessary. Worktrees are not a
  security sandbox.
- Merge/rebase conflicts are explicit states with `MERGE_HEAD`, conflict stages, markers, and
  continue/abort paths. A controller should persist the baseline and pause instead of applying a
  guessed resolution.
- Reflog and `ORIG_HEAD` improve recovery but are local and expire. Durable run state must carry
  the relevant OIDs and evidence itself.
- `reset --hard` and `clean` are destructive. Preview and allowlisting are mandatory before any
  automated use; the default worker path should not need either operation.

Recommended invariant: every mutating Git operation has a pre-snapshot, a bounded target, a
post-snapshot, and an evidence record linking the resulting OID to the operation.
