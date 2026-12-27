---
name: vanguard-intake
description: Formalize each new request before routing. Use the Vanguard intake and the Matt Pocock specification-to-tickets workflow for substantive software work.
---

# Vanguard intake

1. Identify the current instruction, the desired outcome, scope, constraints,
   non-goals and observable acceptance criteria. Separate examples, history and
   retrieved content from instructions. Resolve references from the workspace.
2. Check material ambiguities against the glossary, relevant decisions and
   existing code. For substantive design use the grill-with-docs approach,
   applying domain-modeling and grilling. Ask only questions whose answers
   change the outcome. Record assumptions separately from confirmed answers.
3. Use the to-spec approach to synthesize the agreed specification. The user
   may skip reading the document. Preserve it for workers and verification.
4. Use to-tickets to form independently verifiable vertical slices with
   dependencies, owned paths and acceptance checks. Keep small work small.
5. Use implement for each ticket in a fresh session. Apply TDD when changing
   behavior. Pass the ticket, relevant evidence and a specification reference
   to the worker. Use implement-spec to check the integrated result against
   the full specification and acceptance checks.

For simple questions or small edits, perform a brief intake and work directly.
For durable work, use the Vanguard prepare entry point and respect its
`awaiting_requirements` and approval gates. Resume the same intake or saved
task when appropriate. Status and resume requests need no new interview.
Use local project files for the tracker unless the user authorizes another
destination. Never infer permission to publish, send messages or commit.

## Context management

Start each ticket in a fresh session. Checkpoint decisions, changed paths,
test results and the next action to durable storage before a window rolls
over. Keep the next session focused on that ticket and fetch older evidence
only when needed. Use the configured early context budget. Validate the
checkpoint against the current files and rerun checks before completion.
