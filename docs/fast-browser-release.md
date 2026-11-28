# Fast browser release check

Status: verified on the coordinator desktop, 28 November 2026.

## Environment

- Microsoft Windows 11 Home, build 26300.
- Vanguard `0.7.0`; Codex CLI `0.172.0`, signed in with ChatGPT.
- Node.js `v26.5.0`; npm `11.17.0`; Microsoft Edge `158.0.4370.45`.
- Locked dependency: `playwright-core@1.65.1`.

Commands: `.venv/Scripts/python.exe tools/fast-browser-setup.py setup` and
`.venv/Scripts/python.exe tools/fast-browser-setup.py doctor`. Setup used the checked-in lockfile;
doctor launched headed Edge and completed an MCP `browser_batch` inspect.

## Browser-layer benchmark

Command: `.venv/Scripts/python.exe tools/benchmark-fast-browser.py --trials 3`.

| Median across three trials | Screenshot sequential | Accessible batch |
| --- | ---: | ---: |
| Workflow wall time, after MCP/Edge startup | 634.3 ms | 243.1 ms |
| Browser-reported action time | 632 ms | 243 ms |
| MCP tool calls | 5 | 1 |
| Screenshots | 5 | 0 |
| Accessibility snapshots | 5 | 1 |
| MCP response bytes | 92,930 | 428 |

For this deterministic fixture, the batch route reduced measured browser-layer latency by 61.7%,
tool calls by 80%, and response bytes by 99.5%. This excludes Edge startup, Codex/LLM inference, and
model time to interpret screenshots. It compares an equivalent screenshot-per-action loop implemented
through the same local adapter; it is not a direct end-to-end comparison with Codex's native computer-use
route.

## Vanguard → Codex live acceptance

The disposable localhost registration app was tested with `vanguard plan --profile codex` and
`vanguard run/resume --profile codex`; no local LLM or API key was used. Vanguard generated a one-task
plan and assigned `vanguard-fast-browser`. The Codex CLI launched the task-local MCP server and submitted
the exact form values. The local server recorded `/submitted?name=Ada&track=design&consent=on`, the
agent observed `Registration complete`, wrote `proof.md`, and the acceptance check passed. Vanguard
merged the task into its disposable integration branch with status `complete`. The server was stopped.

The first attempt surfaced Codex's MCP approval behavior: `approval_policy="never"` alone rejects a
non-interactive MCP tool call. The worker now sets `approval_mode="approve"` only on its single
`browser_batch` tool for that invocation. Its existing workspace-write sandbox remains in force, and
the user's Codex configuration is unchanged. The resumed task then passed.

Full regression result: **127 passed, 3 skipped**; `ruff check src tests tools`: **all checks passed**.
With `VANGUARD_TEST_HEADED_EDGE=1`, the browser MCP/origin/form tests completed **17 passed**, including
redirect and alternate-request containment, headed Edge cleanup, and form reuse. The benchmark and the
Vanguard end-to-end task also exercised the real headed workflow.

## Remaining limits and rollback

This is for local web apps with accessible DOM controls. Native desktop applications, canvas-only
controls, and remote sites remain on the existing visual CUA path. Form submissions can still change
the local app, so task instructions must authorize the intended action.

The feature is task opt-in and adds no persistent Codex configuration. To disable it for a task, omit
`vanguard-fast-browser` from that task's skills. To remove only the installed dependency, delete the
gitignored `integrations/fast-browser/node_modules/` directory. To roll back implementation changes,
review and revert only the fast-browser additions in `src/vanguard/agents.py`, `integrations/fast-browser/`,
the skill, related tests, and linked documentation; preserve unrelated work already present in this checkout.

