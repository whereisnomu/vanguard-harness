# Uncle Bob practices in Vanguard

Vanguard's model-invoked [ub-mode skill](../.agents/skills/ub-mode/SKILL.md) adapts selected
engineering practices from the official [unclebob/ub-mode repository](https://github.com/unclebob/ub-mode),
pinned to commit [3da62bf3fcfd2034de41f30d920d2739e566171f](https://github.com/unclebob/ub-mode/commit/3da62bf3fcfd2034de41f30d920d2739e566171f).

The skill keeps three phases: make the requested behavior work, improve the design and checks,
then leave a careful handoff. Its guidance covers small changes, behavior-first checks, domain and
boundary design, root-cause fixes, reversible progress, refactoring, context summaries, and safe
worktree handling. It defers Git actions to Vanguard's project instructions and controller gates.

The [research workspace](../research/uncle-bob-clean-craft/README.md) contains five official source
records, 30 source-linked claims, a synthesis, and the evidence limits. See its
[synthesis](../research/uncle-bob-clean-craft/synthesis.md),
[claims](../research/uncle-bob-clean-craft/claims.jsonl), and
[sources](../research/uncle-bob-clean-craft/sources.jsonl) when checking an adaptation.

Crapper, Dryer, and Mutator remain optional and run only when the exact tool is already available.
They are not installed in this checkout, and no numeric quality threshold is adopted as a Vanguard
standard. The upstream MIT license and local adaptation are recorded in the skill's
[provenance file](../.agents/skills/ub-mode/PROVENANCE.md).
