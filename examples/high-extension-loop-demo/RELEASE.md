# Release handoff

Both supplied checks passed. The review found no release blockers.

## Reproduce

Run from the repository root with an accessible Python 3 interpreter on PATH.

```sh
python -m unittest discover -s tests
python -m loopdemo --loops 3
```

The Windows Store alias failed to launch in this worktree. The checks succeeded with the existing Python 3.11.18 interpreter using these PowerShell commands.

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'
$releasePython = 'C:/Users/admin/AppData/Roaming/uv/python/cpython-3.11.18-windows-x86_64-none/python.exe'
& $releasePython -m unittest discover -s tests
& $releasePython -m loopdemo --loops 3
```

The suite passed all seven tests. The CLI exited with status zero and printed the following output.

```text
Fixed trace: 0 -> 2 -> 7 -> 13
Fixed effective depth: 3
Fixed unique parameter sets: 3
Recurrent trace: 0 -> 1 -> 3 -> 7
Recurrent effective depth: 3
Recurrent unique parameter sets: 1
```

## Review findings

- The fixed runner applies distinct parameter pairs `(1, 2)`, `(3, 1)`, and `(2, -1)` in sequence. Its depth and parameter-set count are both three, independent of the requested recurrent depth.
- The recurrent runner constructs one `(2, 1)` block before the loop and feeds each pass the previous output. Each iteration appends exactly one state. At depth one the tested trace is `(0, 1)` with counts one and one. At depth four, tracing the loop gives `(0, 1, 3, 7, 15)` with effective depth four and one parameter set. Depths above three were checked by inspection because the supplied tests exercise depths one and three.
- Both runners return a frozen result containing a tuple that starts with the initial state. Tests cover exact traces and counts, repeatability with a nonzero start, immutability, invalid Python depths including both booleans, invalid CLI depths, and the required flag.
- The README gives runnable commands, defines both counts, and attributes three research anchors consistently with the primary-source evidence recorded in `research/evidence.md`. The evidence records official proceedings abstracts for Saunshi et al. and Geiping et al. and the arXiv abstract for Kohli et al. The supplied OpenReview record and NeurIPS PDF have direct-access limitations documented there.

## Scope and limitations

The example uses standard-library Python and deterministic affine integer updates. Sharing parameters allows effective depth to vary while the recurrent parameter-set count stays at one. Additional passes add sequential computation and can increase latency. Retaining all states uses more memory as depth and integer sizes grow.

The example contains no attention, Transformer, LLM, or proprietary GPT architecture. It measures neither latency nor model quality and gives no quality or speedup guarantee. The checks ran locally with existing tooling and required no dependencies, weights, or external services.

## Vanguard execution record

Vanguard run `999d4087724d` completed with the `codex` profile authenticated through ChatGPT. No local
LLM was selected. The planner produced five serial worker tasks: evidence, numeric core, CLI, README,
and release review. All five merged; the integration gate passed all seven tests and the CLI demo.

| Worker task | Input tokens | Cached input (included in input) | Output tokens |
| --- | ---: | ---: | ---: |
| Source evidence | 309,271 | 280,960 | 2,017 |
| Numeric traces | 297,820 | 273,920 | 1,719 |
| CLI demo | 224,311 | 201,728 | 1,626 |
| README | 237,457 | 201,216 | 1,800 |
| Release review | 193,795 | 175,360 | 1,619 |
| **Total reported by Codex CLI** | **1,262,654** | **1,133,184** | **8,781** |

The sum of input and output is 1,271,435 tokens, including cached input. Codex CLI counters are not
an official ChatGPT Plus quota or billing measure. This five-task plan is a small-case overhead baseline;
Vanguard's planner prompt was tightened after this run to avoid unnecessary tasks. Any saving from that
change has not yet been measured in a second live run.
