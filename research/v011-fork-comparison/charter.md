# Research charter

## Question
How different is the fork working tree from v0.11.0, and what is the practical significance?

## Scope
Compare the local v0.11.0 tag to the fork HEAD and its tracked and untracked working-tree files. Also distinguish the current parent checkout from the tag. Examine public CLI, runtime, configuration, tests and docs. No remote operations or changes to the fork.

## Subquestions
1. What commits and committed changes exist after the tag?
2. What additional uncommitted changes exist and what behavior do they implement?
3. What quantitative change and verification evidence supports the assessment?

## Completion
Pin OIDs, report measured file/line counts with scope, distinguish implemented features from plans and tests from runtime guarantees, identify risks and unresolved verification. Record local evidence and synthesis.
