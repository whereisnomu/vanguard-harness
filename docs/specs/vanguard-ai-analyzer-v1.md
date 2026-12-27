# Vanguard AI Analyzer v1 — specification

Date: 2026-12-15. Status: v1 implementation and release candidate for Vanguard 0.11.0.

## Goal

Provide a useful local analyzer for AI coding projects and harnesses. It inventories evidence about portability, evaluation quality, recovery, security/privacy, cost/observability, verification and human control. The report helps a developer see what is supported, what is only claimed, and what remains unknown. It is not a security certification, compliance audit or universal leaderboard.

Research basis and limits: `research/vanguard-ai-analyzer-2026/`. The latest harness and benchmark studies reviewed are preprints; vendor docs establish documented capability only. The rubric is a versioned engineering instrument that still needs a pilot for construct validity and false-positive review.

## Interface

- CLI: `vanguard analyze --repo PATH [--format markdown|json]`; `--repo .` is the documented quick start. Markdown is default, output goes to stdout. Exit code 0 means analysis completed, not that the project passed a rating.
- MCP: `vanguard_analyze_project(repo_path)` returns the same schema-v1 report as JSON. It uses the same read-only scanner and requires an explicit local root. The client can request it when the user asks for an analysis.
- JSON schema version `1`; rubric `vanguard-ai-analyzer/1.0.0`; analyzer package version is reported.
- A machine-readable report and a compact Markdown report expose identical finding IDs, statuses, dimensions, evidence and coverage. Results are deterministically ordered and contain no wall-clock timestamp or absolute user path.
- The user chooses one root. The command performs no network access, model inference, client/session/history reads, subprocess execution, project writes or automatic configuration changes.

## Scan boundary

- Read only a documented allowlist of root metadata/doc/source/test paths and text extensions. Exclude `.git`, `.vanguard`, `.tools`, virtualenvs, dependency/build output, session/history directories, user home paths, credentials and dotfiles other than explicitly allowed `AGENTS.md`/`.agents/skills/**` files.
- Do not follow symlinks, junctions or Windows reparse points. Reject a root that is not a real directory. All evidence paths are normalized relative paths beneath the selected root.
- Bound total discovered files (1,000), per-file bytes (1 MiB) and total bytes (10 MiB). Skip binary/oversize/private files with a reason and report an incomplete scan; never silently claim a complete project audit.
- Do not print source excerpts or store an index. Evidence contains path, line number, rule and SHA-256 of the file only. Keep report output bounded and terminal-safe.

## Evidence model

Each criterion has stable ID, rubric version, dimension, title, intent, evidence signals and interpretation. Every finding contains status, confidence, rationale, evidence locators, and limitations.

Statuses are `tested`, `observed`, `declared`, `not_found`, `not_applicable`, `unknown`. This static scanner emits `observed` for a source-code signal, `declared` for docs/config, `not_found` when the bounded scan finds no signal, and `unknown` when scan limits or conflicting evidence prevent interpretation. It never emits `tested`: a test file or configuration is not proof a test ran or passed. `not_found` means only “not found under this scan policy.”

No default aggregate score. Coverage is the per-dimension distribution of criteria by status, with unknown/omitted evidence visible. Any future weighted comparison requires explicit user weights, frozen rubric version, coverage and missing-value disclosure, uncertainty, and sensitivity analysis. Model/harness outcome comparisons require a separate evaluation protocol with fixed tasks, environment, model, tools, budget, evaluator, repetitions and version.

## Rubric dimensions and v1 criteria

1. `portability`: client-specific setup for Codex/OpenCode/Pi; generic MCP/CLI/skill path; per-request hooks clearly separated from MCP/skill connection.
2. `evaluation_validity`: versioned task/environment/evaluator; deterministic acceptance evidence; repeated-trial/reliability reporting; benchmark freshness/contamination notes.
3. `reliability`: durable state/handoff; resume/reconciliation behavior; bounded retries and failure handling.
4. `verification`: tests and independent acceptance/review evidence; candidate/ref scope binding.
5. `safety_privacy`: explicit permissions/approval; project/path scope; untrusted external input; secret/session privacy and retention boundaries.
6. `observability_cost`: model/backend and execution evidence; token/cost/latency coverage and unknown handling.
7. `governance_provenance`: evidence lineage; human review for external effects, trusted policy and release; versioned instructions/skills/dependencies.

A signal in docs/config is a capability declaration, not proof it is active. Source code is an observation of implementation, not runtime operation. A test path only proves that a test artifact exists. No category implies quality or security by itself.

## Acceptance criteria

- AC-01: CLI accepts a selected project, emits Markdown by default and schema-v1 JSON on request; findings sort deterministically and both formats expose the same evidence.
- AC-02: Rubric is versioned and enumerates named criteria, dimensions, status semantics and limitations; no global total is calculated.
- AC-03: Every finding carries a stable criterion ID/status/confidence/rationale/limitation and zero or more relative evidence locators; every dimension reports coverage.
- AC-04: A docs-only fixture yields `declared`; code-only evidence yields `observed`; absent evidence yields `not_found`; a capped/incomplete scan yields `unknown` where interpretation is affected and a visible partial-scan reason.
- AC-05: Repeated runs on unchanged fixture content produce byte-identical JSON and Markdown independent of absolute root location.
- AC-06: Scanner is read-only and local: no network, model call, shell/Git command, subprocess, client history/session or credential/config path is read; project bytes and Git state remain unchanged.
- AC-07: Symlinks/junctions/reparse points are never traversed; path traversal and non-directory roots fail clearly; evidence cannot point outside the selected root. Windows pins checked ancestry and POSIX uses parent-fd anchored operations with checks before and after reads. A POSIX rename can race an in-flight read; when detected, the finding is omitted, and the report remains incomplete. This is not an atomic filesystem snapshot.
- AC-08: Excluded private/build/session dirs and `.env`/credential-like files do not receive a successful metadata/content handle or appear in results, including when a cached Windows directory classification becomes stale; output has no source snippets or sentinel secret strings.
- AC-09: Per-file and whole-scan budgets are enforced and explicit in report metadata.
- AC-10: `vanguard analyze --help` and README/START-HERE docs explain quick start, status semantics, limits and that the tool does not evaluate model quality or install per-request hooks.
- AC-11: Research source/claim ledger validates and synthesis supports the rubric decisions; acceptance and full relevant test/lint commands pass.

## Out of scope

- Running model tasks or declaring Codex/OpenCode/Pi automatically integrated into every prompt.
- Reading or indexing client histories, memories, secrets, arbitrary home directories or the internet.
- Installing extensions or modifying client configuration.
- Security certification, compliance claims, one-number rankings, benchmark execution, or user-weighted scoring in v1.
- Self-modification of policy, skills, prompts, rubric or permissions.

## Implementation approach

Create a pure-Python static analyzer module with a versioned declarative rubric and fixed safe traversal policy. Keep file I/O isolated from rule evaluation so deterministic fixtures can verify safety. Add a CLI renderer and report schema tests. Document current client activation as stages rather than “connected = per-request.” Use a fixture demo only; do not run a real model or inspect real client histories for this feature.
