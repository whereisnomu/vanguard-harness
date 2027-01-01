# Quality gates

Agent-oriented XML reference: [QUALITY-GATES.xml](QUALITY-GATES.xml).
When gates are enabled, Vanguard includes the relevant guidance in worker
handoffs. The selected profiles and optional policies determine which sections
are included. The reference is bundled in installed wheels.

Quality gates compare a candidate with the run's original Git commit. They are
opt-in per trusted `harness.toml` and run at task acceptance, integration and final
verification. An optional after-edit check is available to the built-in worker.
External workers receive the same boundary checks. The native check backend is
required for these gates.

## Configure a project

```toml
[quality.gates]
enabled = true
mode = "new"                  # "strict" rejects all diagnostics
profiles = ["auto"]           # or ["python"], ["rust"], ["typescript"], or a list
after_edit = false            # enable for frequent checks in the built-in worker

[quality.gates.architecture]
warn_lines = 300
max_lines = 500
exclude = ["generated/*"]
architecture_paths = ["src/core/*"]
adr_paths = ["docs/adr/*.md"]

[quality.gates.licenses]
locks = ["uv.lock", "package-lock.json"]
allow = ["MIT", "Apache-2.0", "BSD-3-Clause"]
inventory = "dependency-licenses.json"
```

Only configure lockfiles that exist. Architecture and license policies are
optional. Paths and patterns are relative to the repository. Architecture
patterns require a nonempty changed ADR when a matching file changes. Size
checks count physical lines in changed source files. A file over the maximum
blocks when it grows beyond its baseline size. Existing large files still
produce warnings. Exclusions should be reviewed alongside generated code.

The Python profile runs Ruff lint and checks formatting of changed Python files.
Rust runs locked Clippy and a workspace-wide `cargo fmt --check`. TypeScript
runs the locally installed compiler with `--noEmit`. Auto detection checks
root manifests in both the candidate and baseline. Nested projects need explicit
commands. Tools and project dependencies must already be available. Vanguard
does not install them. Commands can access the network if the tool itself does,
so configure offline flags where required.

Additional trusted checks use argument arrays:

```toml
[[quality.gates.checks]]
name = "unit-tests"
format = "exit"
argv = ["{python}", "-m", "pytest", "-q"]

[[quality.gates.checks]]
name = "custom-lint"
format = "ruff"
argv = ["{python}", "-m", "ruff", "check", "--output-format", "json", "src"]
```

Supported formats are `ruff` JSON, Cargo's JSON messages (`cargo`), TypeScript's
plain `--pretty false` diagnostics (`typescript`), and exit status (`exit`).
Exit checks always require success. In new mode, structured diagnostics are
compared by file, rule and message, with duplicate counts. Moving a diagnostic
within a file does not create debt. A new copy does. Rust compiler errors,
syntax errors from Ruff, malformed or truncated output, unavailable tools and
timeouts cannot be waived as existing debt. TypeScript file diagnostics can be
grandfathered, so add a separate `exit` typecheck or build if a successful build
is mandatory. A clean candidate does not need a baseline invocation.

For comparison Vanguard creates a temporary detached checkout of the original
commit and removes it afterwards. Ignored dependencies are not copied into that
checkout. If a baseline requires locally installed dependencies, arrange an
appropriate trusted command or use strict mode. Checks consume the run's
execution budget. Structured output is bounded at 8 MiB per command.

## Dependency licenses

The offline inventory supports npm package-lock v2/v3, Cargo.lock and uv.lock.
npm license fields are read from the lock. Cargo and uv lockfiles generally
lack license information. Provide reviewed, version-specific evidence for those
packages in the inventory, for example

```json
{
  "packages": {
    "cargo:example@1.2.3": "MIT",
    "python:example@2.0.0": "Apache-2.0"
  }
}
```

An inventory supplies missing metadata and cannot override a license declared
in the lock. Unknown or disallowed licenses block. SPDX expressions support
`AND`, `OR`, parentheses and explicit `WITH` exceptions. An allowed branch
of an `OR` expression suffices. Review the inventory and lockfile changes
before accepting them. Local/workspace packages and npm links are excluded.
This is an inventory policy, not legal advice or proof of the actual contents
of a distributed package. Audit vendored code, model weights and license notices
separately. Do not infer the license of a model from its inference library.

## Run manually

```powershell
vanguard quality-check --repo . --policy harness.toml --base HEAD
```

Vanguard's own CI uses `quality-policy.toml` with the pull request base commit.
Keeping that policy separate from the developer's `harness.toml` avoids applying
repository-specific checks to other projects launched from the same directory.

The command prints JSON and exits 1 on a failed gate. A disabled policy reports
`enabled: false`. Use a trusted policy file because its commands execute locally.
During a run reports are stored in `quality-gates/` under the run directory.
Reports identify the baseline and candidate revision and show new diagnostics,
resolved counts, architecture findings and license violations. Inspect the
report before treating a completed run as verified. Existing coverage,
benchmark, eval and explicit check settings continue to apply independently.
