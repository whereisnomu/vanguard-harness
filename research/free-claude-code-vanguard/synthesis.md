# Synthesis

## Result (2026-12-03)

The requested name “free-cloude-code” most likely refers to Alishahryar1/free-claude-code (FCC). I treat this as an assumption, not a confirmed repository name. FCC `main` was pinned to `724c005548301fcc2b105dc0b74e192a668131a3`; the local Vanguard checkout started at `79b339c02728900522a148016dbed41fc5254447` and already had 18 uncommitted entries before this research folder was created. See the [FCC note](notes/fcc.md) and [Vanguard note](notes/vanguard.md).

### Findings

- **The core products are complementary.** FCC's package describes a local proxy for coding agents and OpenAI-compatible providers. Its model router maps public model names to provider/model targets and supports configured fallback candidates. That makes FCC primarily a model/client access layer [C-001] [C-003]. Vanguard sits above coding agents as a project workflow controller: goal/spec, task DAG, worker/integration worktrees, checkpoints and controller-owned verification [C-005] [C-006].
- **FCC has more than a proxy.** It also offers a browser-facing, persistent Code Sessions feature with session/run history stored in SQLite. The reviewed session API takes a working directory and sends interactive turns to a selected harness; the browser bootstrap currently names Codex only. This is meaningful session UX, but differs from Vanguard's task graph and Git acceptance lifecycle [C-002] [C-005].
- **Provider resilience favors FCC.** FCC has explicit request routing, ordered model/provider fallbacks and state-aware streaming transitions. Vanguard offers configurable worker profiles (Hermes default, with Codex and local profiles) but the inspected configuration does not present FCC's catalog/fallback surface [C-003] [C-005]. A small optional gateway adapter would preserve the distinction between provider routing and task control [C-011].
- **Repository lifecycle and evidence favor Vanguard.** Vanguard declares literal task paths, records Git snapshots and check outcomes, and reruns acceptance/integration checks under controller ownership. It also supplies research source/claim ledgers and project-scoped evidence-linked memory. FCC's reviewed code-session store persists interactive conversation/run state, but no equivalent task-level Git integration ledger was identified in the inspected surfaces; this is a bounded static review, not proof of absence across all code [C-002] [C-006] [C-007].
- **Neither worktree nor local proxy implies a full security sandbox.** FCC constrains Admin access to loopback and documents optional proxy bearer auth. Vanguard adds path contracts and human approval around consequential task starts, while its own docs explicitly say worktrees are not OS sandboxes and controller acceptance commands run as the user [C-004] [C-008].
- **Operational caveats are concrete.** FCC's current metadata requires Python `==3.14.10` and declares `AGPL-3.0-only`; the local Vanguard package says Python `>=3.12` and version `0.9.3`, but this checkout's package metadata and root files do not establish its license [C-010]. FCC's free-tier availability is a provider-controlled upstream claim, not a guaranteed free service [C-001].
- **Vanguard's strict clean-tree check interrupted the ordinary task workflow here.** `vanguard_prepare_task` returned the expected clean-project error with the pre-existing dirty tree. The separate Vanguard research workspace path worked and kept new artifacts in its dedicated directory [C-009]. This is a useful candidate for a read-only research/intake mode that pins its input snapshot without creating worker worktrees.

### Practical choice

Use FCC when the main job is routing several coding clients through a broad provider/model menu, managing model fallbacks, or using its local admin/browser/messaging surfaces. Use Vanguard when the main job is carrying a repository change through specification, dependent tasks, isolated worktrees, verifiable acceptance and durable handoff. For an existing Vanguard setup, FCC is better evaluated as an optional model gateway for selected workers than as a replacement controller; this pairing has not been runtime-tested [C-001] [C-005] [C-011].

### Improvement candidates for Vanguard

1. **Read-only intake/research against dirty trees — medium priority, low-to-medium cost.** Capture `HEAD` plus a manifest/hash of selected working-tree inputs; do not create worker worktrees or run checks in this mode. This would preserve the current gate for code-mutating task runs while allowing reviews like this one [C-009].
2. **Optional OpenAI/Anthropic/Gemini-compatible gateway profile — medium priority, medium cost.** Keep FCC optional and validate model names, auth, streaming and tool-call semantics before declaring compatibility. Avoid copying its provider catalog [C-001] [C-003] [C-011].
3. **Run controller checks in a stronger subprocess boundary — high priority, high cost.** Worktree and path validation limit workflow scope but do not constrain an acceptance command running with the user's OS permissions [C-008].
4. **Record backend fallback provenance and request cost — medium priority, medium cost.** A concise trace of attempted providers/models, failure category, whether output was released, and fallback usage would help diagnose noisy runs [C-003].

### Limits

This was static source/documentation review only. FCC was neither installed nor executed; tests, model quality, performance and advertised provider coverage were not independently checked. The public README's provider/harness counts and “free tokens” figure remain project claims. The current Vanguard worktree was dirty and included local edits to `src/vanguard/agents.py` and `src/vanguard/learning.py`; the reviewer confirmed those edits do not change the product-boundary findings. No integration between FCC and Vanguard was built or tested. The research is ready for human review, not for automatic promotion to shared knowledge.
