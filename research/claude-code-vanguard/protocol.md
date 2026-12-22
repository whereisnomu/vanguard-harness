# Research protocol

## Search plan

Run 2026-12-03. Sources: official Claude Code docs at `code.claude.com`; local Vanguard source/docs pinned to starting HEAD `79b339c02728900522a148016dbed41fc5254447`. Queries include: `Claude Code headless -p output-format json`; `CLI reference --tools --allowedTools --setting-sources --restricted`; `Agent SDK overview Python/TypeScript/subprocess`; `Claude Code permissions dontAsk`; `Claude Code legal authentication OAuth API key`; and local search for `CodexClient`, `HermesClient`, profile resolution, execution, evidence and clean-tree gates.

Subquestions: CLI/SDK contract; authentication/billing and embedding constraints; permissions and config loading; Vanguard integration seams; minimal implementation and verification.

## Source policy

Use official Anthropic docs for current behavior and policy; use local files at the recorded Git OID for Vanguard implementation. Avoid search snippets when a full official page is available. Record exact page section/line locators and whether evidence is documentation, source code, or runtime observation. No external model request, installation or credential inspection. Do not copy lengthy source text.

## Record format

Append one JSON object per line to `sources.jsonl` and `claims.jsonl`. Source IDs are `S-001...`, claim IDs `C-001...`. Source records use `publication_date: null` when the living page has no stated date. Each claim evidence item identifies a known source and exact locator. Dates use `YYYY-MM-DD`.

## Inclusion and exclusion

Include official Claude Code documentation directly related to CLI automation, CLI flags, permissions/configuration, Agent SDK and legal/auth usage, plus current local Vanguard files that define backend integration and controller gates. Exclude social posts, third-party blogs, promotional performance claims, package installation, live inference, and the previously studied `Alishahryar1/free-claude-code` project because this question concerns Anthropic's official product.

## Synthesis and review

Separate official documented behavior, local-code observations and design inference. Track open version/runtime questions. Research validation checks source/claim links; it does not prove a live model call or policy compliance in every deployment.