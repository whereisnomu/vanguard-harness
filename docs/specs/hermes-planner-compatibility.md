# Hermes planner compatibility

## CLI-source evidence: framing and legacy ID

The local Hermes release source independently confirms the framing. In
`hermes_cli/cli_single_query.py:285–326`, the quiet text path prints the response to stdout and
emits `session_id: {cli.session_id}` on stderr, preceded by a newline. Vanguard's
`src/vanguard/process.py` merges stdout and stderr. The fresh CLI session uses `new_session_id`
(`hermes_cli/cli_init_mixin.py:414`), which formats `%Y%m%d_%H%M%S` plus `_` and six lowercase
hex digits (`session_rules/session_ids.py:50–60`). Together these establish the legacy trailer
`session_id: [0-9]{8}_[0-9]{6}_[0-9a-f]{6}`, not the gateway ID grammar. See the
[Hermes CLI reference](https://github.com/nousresearch/hermes-agent/blob/main/website/docs/reference/cli-commands.md)
for one-shot exit semantics; nonzero is a failure even when output exists.

## Controller-supplied observations: gateway and readiness

The controller reports that Hermes emitted a complete plan but exited 1 with `--max-turns 1`.
A temporary `--max-turns 4` run exited 0, but the final trailer caused the parser to report
extra data. The controller supplied the sanitized trailer shape `session_id: local-[0-9a-f]{64}`
and separately reported local readiness (`READY`). The gateway allowlist entry is based on that
observation, not on the cited CLI source. This task did not rerun readiness or call the live
model; it uses synthetic IDs, not a raw transcript or real session ID.

## Interface and acceptance

- `HermesClient.complete(messages, tools=None)` still returns an assistant message with JSON
  text and empty usage on success. `make_plan` keeps its existing JSON parsing, goal handling,
  and `contracts.validate` call.
- Only the Hermes planner passes an explicit `--max-turns 4`. It rejects every nonzero exit
  before inspecting the merged output, even when the output contains a complete plan.
- Exit 0 requires exactly one JSON object with optional JSON whitespace, followed optionally
  by one matching final trailer on its own LF or CRLF line. The exact label `session_id:` and
  one ASCII space must be followed by either the legacy ID or `local-` plus exactly 64 lowercase
  hexadecimal characters, with no other text on the line. A line ending and whitespace may
  follow the trailer. No JSON is recovered from prose or Markdown fences. Reject malformed
  JSON, non-objects, invalid plans, extra JSON values, unrelated output, and malformed,
  nonfinal, or repeated trailers.

Non-goals: changes to the plan contract, prompt or CLI output format, preflight, provider
routing, workers, other backends, or orchestration. No retries, publication, or prototype;
fixture tests exercise the deterministic boundary without rerunning Hermes.

## Fixture checks

Run from the assigned worker worktree with the supplied interpreter (commands shown in Bash):

```bash
'C:/Users/admin/Desktop/projects/vanguard-harness/.venv/Scripts/python.exe' -m pytest -q tests/test_hermes_planning.py
'C:/Users/admin/Desktop/projects/vanguard-harness/.venv/Scripts/python.exe' -m ruff check src/vanguard/agents.py tests/test_hermes_planning.py
```

**Gateway RED (pytest, before the allowlist change):** exit 1, 1 failed and 23 passed.
The valid gateway case failed with `AssertionError: Valid Hermes plan was rejected: Extra data`.
The short, uppercase, and extra-suffix gateway cases were already rejected as expected.

**Gateway GREEN (pytest, after the allowlist change):** exit 0, 24 passed. This includes the
bare and legacy plans, strict one-object parsing, plan validation, and nonzero exit cases.

**Ruff:** exit 0, `All checks passed!`

## Local release handoff

The gateway task changes three files: `src/vanguard/agents.py` adds one alternative to the
existing trailer allowlist; `tests/test_hermes_planning.py` adds four subprocess-stubbed cases;
and this spec records the evidence and checks. The fixtures do not verify live gateway behavior,
model quality, authentication, or readiness. Nothing was committed or published; the outer
controller owns integration. To roll back, revert only this task's changes in those three files.
