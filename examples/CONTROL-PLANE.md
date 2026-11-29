# Local control plane example

From the Vanguard checkout, run the fixture with the installed Python environment.
Pytest creates disposable local Git repositories and uses scripted model replies.

```powershell
.venv/Scripts/python.exe -m pytest -q tests/test_control_plane_envelope.py tests/test_control_plane_policy_evidence.py tests/test_usage.py
git diff --check
```

To keep the fixture artifacts at a known location, choose an unused disposable directory
for `--basetemp`. Pytest manages and removes previous contents of that directory.

```powershell
$fixtureDir = Join-Path ([System.IO.Path]::GetTempPath()) ("vanguard-policy-" + [guid]::NewGuid())
.venv/Scripts/python.exe -m pytest -q --basetemp $fixtureDir tests/test_control_plane_policy_evidence.py
Get-ChildItem $fixtureDir -Filter dispatch.jsonl -Recurse
```

Each fixture's `run` directory contains `envelope.json`, `dispatch.jsonl`, and
`state.json`. In the ordering fixture, find the model and tool `allow` rows immediately
before their dispatches. Join on `correlation_id` to find the corresponding results.
The fixture reports one known USD 0 call and one unknown call. In the scope fixture,
the tool has a deny row with `outside_scope` and no result. The review fixture writes
`review_required` before worker launch and marks the task failed. The continuation
fixtures preserve the original entries and correlate fresh observations with the
continued attempt or the new attempt created by `--retry-failed`.

For an approved local plan, the launcher inherits the flag or you can set it before
the CLI call.

```powershell
$env:VANGUARD_CONTROL_PLANE = "1"
vanguard run <plan.json> --repo <clean-repo> --run-dir <new-durable-run-dir>
vanguard usage <new-durable-run-dir>
Remove-Item Env:VANGUARD_CONTROL_PLANE
```

Start a separate run after removing the flag to use off mode. An enabled run resumes
with its saved envelope when the flag is unset. Its `rollback_target` is the original
base commit. Give that OID and the run artifacts to the controller for manual recovery.

For security review, count expected dispatches and compare them with journal decisions
and results per route. Inspect unmatched billable allows and results with missing
usage or price, then record which provider or adapter boundaries remain opaque.
Repeat alongside scope and integration checks on the reviewed result.
