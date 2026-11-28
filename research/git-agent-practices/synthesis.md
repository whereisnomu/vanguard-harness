# Synthesis

## Evidence-backed conclusion

The safest useful Git model for an agent is not a larger command allowlist. It is a bounded state
machine: one task, one literal ownership set, one dedicated worktree/branch, observable checks,
controller-owned integration, durable evidence, and a separate gate for external publication.
This is supported by [C-001]–[C-012].

## Adopted rules for Vanguard

### Worker

- Work only in the task worktree and declared literal paths.
- Do not commit, merge, rebase, reset, clean, delete branches, or push unless the task contract and
  the controller explicitly authorize that operation.
- Before handoff, report exact checks and observed results, not a success summary.
- Leave a clean or explicitly paused worktree; preserve unknown external-command outcomes.

### Controller

- Snapshot repo root, worktree path, branch, HEAD OID, and `status --porcelain=v2 -z --branch` before
  and after Git mutations.
- Compare staged and unstaged diffs separately; run `diff --check`; compare changed paths to the
  task's literal ownership set.
- Record `MERGE_HEAD`, `ORIG_HEAD`, and relevant reflog position when an operation can alter refs.
- Treat conflict as a resumable state. Preserve evidence and pause rather than auto-resolving.
- Use dry-run/allowlist gates for reset/clean; never use `--hard`, `-x`, `-X`, or force options as
  an implicit cleanup shortcut.
- Remove worktrees only through the Git lifecycle and prune only confirmed stale metadata.

### Remote repository

- Use a topic branch and PR for integration into the default branch.
- Require branch protection/rulesets for PR, reviews, required checks on the latest SHA, and no
  force-push/deletion. Keep agent credentials below Admin/bypass by default.
- Use CODEOWNERS with required owner approval where ownership matters.
- Require signed commits only when a managed signing identity exists and both local and GitHub
  verification are observable.

### Human gate

Require explicit approval for expanding scope, changing branches/refs destructively, credentials,
commit/push/deploy, or any action whose remote effect cannot be proven locally. A remote GitHub
connection is not evidence that a push or merge is authorized.

## What this changes in the current project

Vanguard already implements most local isolation and merge gates. The first safe increment is
documentation plus a small machine-readable Git state helper/test, not a broad refactor or an
automatic push/merge subsystem. The remote branch policy is documented separately because it depends
on the user's GitHub plan, identity, signing setup and chosen reviewers.

## Limits and unresolved questions

- Git reflogs are local and expire; they cannot replace durable run evidence.
- Worktrees share refs and object storage; they are not OS sandboxes.
- GitHub's plan, ruleset configuration, App identity and signing keys were not changed by this
  study.
- Whether this repository should enable branch protection, a CODEOWNERS owner, signed commits, or a
  merge queue is a separate account-level decision.
