# Vanguard 0.10.0 — AgentOS Windows v1.1

Released 2026-12-13.

## What changed

- Universal quick start for installed Codex, OpenCode and Pi clients, plus the standalone terminal
  launcher.
- OpenCode Desktop CLI discovery without requiring a PATH entry, with a diagnosable explicit
  executable override.
- Bounded session search across Harness, Codex, OpenCode and Pi. Metadata search can span projects;
  content search is explicitly scoped to one current Git project and reports incomplete sources.
- Interactive CLI-only session import. The exact preview is reviewed and confirmed before one
  Vanguard plan is prepared. The plan is not started automatically; MCP supports search and preview.
- No transcript index, background history scan or cross-project content read.

## Checks

Verified on the release candidate:

- `pytest -q`: 518 passed, 32 skipped.
- `ruff check src tests tools`: passed.
- `pytest -q -s tests/agentos_windows_v11_demo.py`: 1 passed; output labelled `FIXTURE`.
- Installed OpenCode Desktop 2.5.1 smoke: connect passed; current-project and all-project metadata
  lists passed with zero records in the isolated profile; content endpoints were unused and no
  config writes were observed.

The exact release commit and remote result are recorded in the ignored task evidence after commit
and publication.

## Limits

Secret redaction uses known patterns and is best-effort. OpenCode and other client history formats
can change; unsupported or failed adapters are reported in partial search results. The release tag
is local; this project does not publish a GitHub Release.
