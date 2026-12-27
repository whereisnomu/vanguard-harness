---
name: vanguard-ai-analyzer
description: Run Vanguard AI Analyzer to inspect a local project's static AI harness evidence, coverage and limitations. Use when the user requests an AI Analyzer project report.
---

# Vanguard AI Analyzer

Resolve the local project root from the workspace. Call
`vanguard_analyze_project(repo_path)` when the Vanguard MCP tool is available.
If it is unavailable, use `vanguard analyze --repo <root> --format json` with
the installed CLI. Report the fallback if it affects the result.

Summarize findings by dimension, cite relative evidence paths and lines, and
explain partial scans and unknowns. The analyzer inventories static evidence.
It does not run tests, evaluate a model, certify security or assign a total score.
Run it when requested or when its evidence is useful to the current task.
Do not install tools, change project files or launch a worker to produce a report.
