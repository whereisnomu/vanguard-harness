# Coordination scenarios

Run the deterministic suite from the repository root

```powershell
.venv/Scripts/python.exe tools/benchmark_coordination.py
.venv/Scripts/python.exe tools/benchmark_coordination.py --output coordination-report.json
```

The versioned manifest fixes scenario names, worker counts and expected outcomes. The report includes the manifest hash, observed outcomes, elapsed time, merged task counts, additional attempts and blocker codes. The suite creates disposable Git repositories and uses fixture workers. Timing includes Git and check execution on the current machine.

This suite validates coordination behavior. It cannot establish model productivity. For model comparisons, freeze task plans, commits, checks, budgets and seeds. Run single-worker and two-worker conditions with each provider separately. Record completion, conflict categories, retries, time to verified merge, tokens and cost. Compare matched tasks and report failures alongside successes.
