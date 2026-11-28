# Remote controls

Sources: [S-009]–[S-014].

GitHub is the authoritative layer for remote identity and merge policy. Local Vanguard checks can
prepare and verify a change, but cannot prove reviewer identity, CODEOWNERS semantics on the PR's
base branch, the trusted source of a status check, bypass permissions, or GitHub's final signature
verification state.

Recommended repository policy for an agent-operated project:

1. Protect the default branch and require a pull request before merge.
2. Require relevant status checks on the latest commit, with the expected check source where the
   provider supports it.
3. Require code-owner approval for owned paths; protect the CODEOWNERS file itself.
4. Block force-push and deletion on protected branches; do not give the agent bypass/admin access.
5. Use signed commits only when a managed bot/user signing identity is actually available.
6. Keep branch cleanup conditional on the remote PR being merged or closed and the branch no longer
   being referenced by another open PR.

The harness should document and locally mirror these rules, but should not claim to enforce the
remote parts without observing GitHub state.
