# Worker capability catalog and task classification

The worker capability catalog describes the skills in the Harness installation and the registered
worker functions. Call `build_catalog(skills_root)` with the same installation skill root passed
to worker execution, typically `.agents/skills` beneath the Harness root. The result is a
JSON-ready object with `skills` and `tools` arrays, each sorted by name.

- Each skill contributes its `name` and `description` from the UTF-8 frontmatter of its immediate
  child directory's `SKILL.md`. Its lowercase ID must match the directory name and be unique.
  The reader supports plain and quoted text and folds indented description blocks into one line.
  The scan allows up to 256 root entries and 128 skills. Each frontmatter block is limited to 8 KiB
  and each description to 1,024 printable characters. Traversal, symlinks, Windows reparse points,
  and invalid skill metadata raise a contract error.
- Each tool contributes its registered `name` and `description` plus `backends` and
  `required_skills`. Shared worker functions have an empty skill list. The local worker registry
  exposes `cli_anything_catalog` with `cli-anything` and `modern_web_guidance` with
  `modern-web-guidance`. Their registry entries remain visible if the corresponding skills are absent.

Version 1 tasks may omit `classification`. When present, it is an object containing the following fields.

| Field | Contract |
| --- | --- |
| `intent`, `domain` | Nonblank text of up to 100 characters each |
| `rationale` | Nonblank text of up to 500 characters |
| `confidence` | Finite JSON number in the inclusive range 0 to 1 |
| `tools` | Up to 32 unique selected specialized worker function names |
| `unavailable` | Up to 32 unique identifiers for mandatory unavailable capabilities, such as `skill:example` |

Tool names start with a lowercase ASCII letter and contain up to 64 lowercase letters, digits,
or underscores. Unavailable capability identifiers start with a lowercase ASCII letter or digit and
contain up to 100 lowercase ASCII letters, digits, underscores, hyphens, or colons.
The task's existing `skills` field remains the canonical skill selection.

The v1 contract checks classification shape independently of any installation. CLI `plan`, MCP
preparation, the terminal launcher and Desktop all call `make_plan` with the selected profile's
backend and the Harness skill root used for execution. The planner passes the catalog and
`worker_backend` in one model call. An invalid response surfaces immediately and produces no
reviewable plan. Prepared jobs keep the profile name for execution and hash the classified plan
for review through the existing approval flow.

The planner requires classification on every generated task. Before returning a plan, it checks
the v1 contract and validates each route against the catalog and backend. A route fails with its
task ID and capability details when it declares mandatory unavailable capabilities, selects a missing
or backend-restricted skill, or names a tool that is unknown, shared, unsupported by the backend,
or missing a required selected skill. Researcher tasks also require the installed
`vanguard-research` skill that workers load automatically. Shared tools are implicit.

Before creating worktrees, execution validates classified tasks with the installed catalog and
the effective backend for each task role. It repeats validation on resume and requires the stored
route to match the effective route. Unclassified v1 tasks keep their existing execution behavior.

The local worker advertises shared functions and the specialized functions selected by both
classification and the corresponding skill. Requests outside this set cannot execute, including
requests restored from a checkpoint. The control-plane tool allowlist uses the same selection.

For classified tasks, the task record in `state.json` and the evaluation attempt manifest record
the backend, selected skills and classification under `route`. Local worker traces continue to
record actual tool requests and results. With the control plane enabled, its dispatch journal
records policy decisions and outcomes.
