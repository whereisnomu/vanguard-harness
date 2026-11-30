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
