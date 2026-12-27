# Harness Outcomes: implemented surface and controller handoff

The outcome work is opt-in. Existing v1 plans without `plan_contract: "outcomes-v1"` keep
their legacy validation and execution behavior. Strict validation applies only to plans that opt
in. Capability reports describe evidence for the selected route; they do not probe installation,
authentication, or live readiness. There is no implicit provider fallback.

## Compact diagnostics

Use `vanguard release-status <run-dir>` or MCP `vanguard_release_status(repo_path, run_id)`.
The read-only report combines the saved worker backend when unambiguous, route capabilities,
deadline diagnostics, current controller-verified outcomes, scorecard and handoff summaries.
Unknown evidence stays unknown; missing usage and cost are not converted to zero. The report's
`live_gates` entries remain `not_run` or `blocked` until independent evidence is supplied. The
`controller_gate.status` is `not_decided` and `release_claim` is always false: this command does
not promote a candidate.

The disposable VS Code helper can prepare, inspect, and read back a disposable settings profile.
It does not provide the required native UI verdict. That check requires a controller-operated
client UI; if that facility is unavailable, record the gate as `blocked`, with no claim of native
UI support. The same applies to the real browser scenarios when their live prerequisites are
missing. A skipped scenario is not a pass.

## Independent controller acceptance

Run from the accepted integration checkout with the installed Vanguard Python and its source
selected explicitly:

```powershell
$vanguardPython = 'C:/Users/admin/Desktop/projects/vanguard-harness/.venv/Scripts/python.exe'
$env:PYTHONPATH = '<accepted-integration>/src'
& $vanguardPython -m pytest -q
& $vanguardPython -m ruff check src tests tools
& $vanguardPython tools/demo.py
& $vanguardPython tools/check_ui_outcomes.py --require-live
```

Then perform the disposable VS Code UI journey and rollback in
`docs/harness-outcomes-2026-acceptance.md` (G4), run the frozen baseline/candidate comparison,
and review the exact candidate diff against `docs/specs/harness-outcomes-2026.md` (G6). Preserve
the command, exit code, backend/model, exact HEAD and candidate revision, and artifact paths/hashes
for each gate. Keep unavailable live gates visibly blocked; a skipped browser or VS Code scenario
does not satisfy acceptance.

Rollback is a controller decision. Disable the opt-in outcomes behavior or use a fresh legacy run;
never downgrade a saved run state. For app settings, use the transaction rollback only after its
matching after-state check. For Git recovery, use the recorded OIDs and
`docs/GIT-FOR-AGENTS.md`; do not reset or restore from a worker handoff. No push, PR, or deploy is
part of this gate. Release remains undecided until the independent controller records all required
evidence and makes the G6 decision.
