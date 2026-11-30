# Durable stop reasons — controller evidence

## Base and recovery

- Base: `423234d4af79312b046035cb109afc5123de2c72`.
- The Hermes worker was started through Vanguard with the approved task plan. Its provider returned HTTP 429 after three attempts (`.vanguard/runs/dbaac28788d0/evidence/hermes-durable-stop-reasons-1.json`); no implementation was completed by Hermes.
- The controller preserved the worker's RED artifacts and implemented the scoped change in the terminal worker worktree. This is controller recovery, not a claim that the failed Hermes task completed successfully.

## Assertion-level checks

- RED: `pytest -q tests/test_durable_stop_reasons.py` — `16 failed, 3 passed in 21.59s`; failures observed the old default `120` and missing stop ledger.
- GREEN: `pytest -q tests/test_durable_stop_reasons.py` — `19 passed in 57.77s`.
- Ruff on changed source and focused test: passed.
- `git diff --check`: passed.
- The focused tests cover default/explicit check budgets, all mapped stop categories, bounded append-only records, secret/error-message exclusion, unchanged events/results, pause/resume without duplicate append, retry behavior, interruption, and ledger I/O failure isolation.

## Scope and safety

- `stop-reasons.jsonl` is run-local diagnostic evidence only. Resume/retry decisions do not read it, and the public event/JSON/MCP/Git contracts are unchanged.
- The original workspace was not modified; all recovery edits are in the dedicated Vanguard worker worktree. Commit, integration, and release verification remain controller-owned.
- The three authorized integration checks and the full release verification are pending after this recovery commit.

## Controller integration

- The first control-plane integration run exposed a compatibility regression: changing the internal default also changed the versioned `envelope.json` and `run-envelope.json` timeout fields, so reconciliation reported `task_envelope_mismatch`.
- Controller fix: keep the legacy public envelope budget at `120` for the new default while using `self.timeout` (`300` by default, or an explicit override) for actual acceptance/check execution. Existing explicit non-default timeout visibility is preserved.
- `pytest -q tests/test_runner.py tests/test_runner_heartbeat.py tests/test_durable_stop_reasons.py` — `51 passed in 392.14s`.
- `pytest -q tests/test_continuation.py tests/test_cli_continuation.py` — `11 passed in 74.99s`.
- `pytest -q tests/test_contracts.py tests/test_control_plane.py tests/test_control_plane_envelope.py tests/test_control_plane_reconciliation.py` — `56 passed in 178.24s`.
- Targeted reconciliation after the fix: `16 passed in 119.02s`.

## Release verification

- Full release pytest: `310 passed, 3 skipped in 821.60s`.
- `ruff check src tests tools`: passed.
- `git diff --check`: passed.
- `python tools/demo.py`: passed with fixture backend (`NO AI`), both demo tasks merged and run status `complete`.
