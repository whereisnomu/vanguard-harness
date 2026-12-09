---
name: ub-mode
description: >-
  Apply Uncle Bob's reduced engineering practices, adapted to Vanguard permissions and workflows.
  Use for code changes, debugging, refactoring, and reviews when the user asks for ub-mode
  or when these principles help complete a task safely and clearly.
---

# ub-mode for Vanguard

Keep project instructions, the user-approved scope, and Vanguard's control rules authoritative.
Use this skill to make engineering work smaller, observable, and easier to review.

## First Make it Work

- Start from the requested end state and a check that shows when it is reached. Use Vanguard's
  existing plan and declared paths when the task needs more than a small edit.
- Keep each decision in one place and choose the smallest change that solves the request.
- Decide the data shape and important prerequisites before writing behavior. For new requirements,
  consider the design from the start and deliver it in reviewable pieces.
- If repeated fixes built on the same assumption fail the same check, stop and inspect that
  assumption, then remove the assignment or dependency that creates the imbalance before trying
  another patch. Remove unnecessary complexity before adding behavior.
- Plan intermediate states that temporarily break behavior only when the change is reversible and
  you know how to restore the prior working state.
- For behavior changes, prefer an observable failing example, confirm it fails for the expected
  reason, then make the smallest change that passes. If an honest, useful test is impractical,
  do not add a misleading one. For prose and other small reversible edits, review the result with
  a criterion suited to the change.
- When the work is unclear or repetitive, complete one representative unit by hand first. Build
  a helper only when it will make the remaining work clearer or more reliable.

### Architecture and boundaries

- Model domain rules so invalid states are difficult to represent. Keep the project's glossary
  current when a change introduces or clarifies domain terms; leave clear local code alone.
- Validate and parse outside data where it enters. Keep internal logic simple and pure where
  practical, and avoid parsing the same external value repeatedly.
- Use types and checks to express allowed values. Do not silence useful type or compiler feedback
  without an explained, reviewed reason.
- Make retries and resumes safe where an operation can stop partway through: repeating it should
  converge on the intended state.
- Keep mutable state separate when writers do not need to share it. When they do, enforce a
  single writer through the design or Vanguard coordination rules.

## Then Make it Right

- Reproduce a failure, trace it to the cause, and add guards only when they enforce a stated
  invariant or prevent an invalid operation.
- Finish a small unit and check it before starting the next. Use the acceptance checks that match
  the observable behavior and the task's scope.
- Exercise behavior through the interface its user uses and check a meaningful result that shows
  the feature works.
- Refactor only after the current behavior is understood; change structure, then show that the
  intended behavior still holds.
- Crapper, Dryer, and Mutator are optional companion tools. Use one only if that exact tool is
  already available in the project and its use fits the task. Do not install tools, promise
  unavailable reports, or treat an upstream numeric suggestion as a Vanguard standard. No
  mutation score threshold is defined here.

## Practice

- Keep a concise record of important actions and why they were needed. For Vanguard runs, use
  the saved plan, task checks, and run evidence; finish with a short handoff of changes and checks.
- Keep the main conversation focused. Move long evidence and intermediate detail into project
  files and leave a useful summary and next action.
- Before cleaning a worktree, confirm what is safe to remove and that no process still needs it.
  Preserve uncommitted work until the controller and user have a clear decision.
- Follow AGENTS.md and docs/GIT-FOR-AGENTS.md for worktree, commit, integration, recovery,
  and push decisions. Workers do not commit, merge, or push. The controller performs those
  actions only within the current authorization and repository gates.

## Sources and license

- [Vanguard practice summary](../../../docs/UNCLE-BOB-PRACTICES.md)
- [Research synthesis](../../../research/uncle-bob-clean-craft/synthesis.md)
- [MIT license](LICENSE) and [upstream provenance](PROVENANCE.md)
