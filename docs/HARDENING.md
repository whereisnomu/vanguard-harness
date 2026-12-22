# Vanguard 0.12 hardening notes (research fork)

Status: working branch `research/0.12-hardening`, based on upstream 0.11.0
(`a1316c5f`, tag `v0.11.0`). This fork exists to test fixes for the problems
found during the read-only review of the installed 0.11.0 wheel.

## Local changes on this branch (19 December 2026)

- Approval token check removed from the MCP server. A risky plan still returns
  `approval_required` until the client calls `vanguard_run_task` with
  `approved=true` after asking the user in chat. `vanguard approve` and
  `vanguard/approvals.py` remain for compatibility, but the server does not
  consume their token.
- Prompt caching help: the system message is identical across tasks of one
  backend; `AGENTS.md`, selected skills and the task data moved after the
  shared goal/spec part of the first user message.
- `usage_report` adds `api_cache` (measured calls, prompt tokens, cached tokens,
  hit ratio) from OpenAI- and Anthropic-style usage fields, plus `quality`
  (per-task attempts, repair passes, first-pass result and repair rate, and the
  saved plan's approval gate decision with reasons when `plan.json` exists).
- Optional profile fields `prompt_cache_key` and `prompt_cache_retention` are
  sent to OpenAI-compatible endpoints only when configured.
- Skills ecosystem: new `vanguard/skills.py` and `vanguard skills
  list|validate|install`. It checks `SKILL.md` front matter, name/folder match
  and the 20,000-byte worker limit, shows installation state, and copies skills
  to `~/.agents/skills` and `~/.codex/skills` without overwriting different
  copies unless `--replace` is passed. See `docs/SKILLS.md`.
- Regression eval set: new `vanguard/eval_set.py` and `vanguard eval-set
  [case-id ...]`. It runs deterministic cases in a temporary Git repository
  with a scripted worker (first pass, bounded repair, failed check, scope
  violation, RED gate, RED gate not reproduced, paused/resume, dependency
  failure, two approval-gate cases) and compares expected evidence: run/task
  status, attempt, repair count, worker calls, evidence files, integration
  files and the derived gate. It makes no model or network call;
  `tests/test_eval_set.py` runs it in CI, and the workflow has an explicit step
  for it.

## Why this fork exists

The installed tool had four independent sources of truth (global `uv tool`
0.11.0, checkout `.venv` 0.11.0, checkout `src/` 0.9.3, and a long-running MCP
process started before the upgrade). Two of them caused user-visible failures:

1. `harness.toml` was looked up inside the installation directory
   (`Path(__file__).parents[2]`), where a wheel has no config file.
2. Every mutable file (`.vanguard/`, `memory.sqlite3`, skills) lived in the
   same installation directory, so `uv tool upgrade` silently deleted run
   history, memory and skills.

Both are fixed here, together with the security and Windows issues that the
review confirmed.

## What changed

### Configuration and data separation

- New `vanguard/paths.py`. Resolution order for configuration:
  `--config` → `VANGUARD_CONFIG` → `./harness.toml` (project) →
  `%LOCALAPPDATA%/vanguard/harness.toml` (`$XDG_DATA_HOME/vanguard`
  elsewhere) → install root → packaged defaults.
- `vanguard init` writes a user-level configuration and never touches an
  existing file without `--force`. `vanguard paths` prints every resolved path
  and the source that won.
- State follows the configuration file (`<config dir>/.vanguard`), not the
  package. With no configuration at all, it goes to the data directory.
- Packaged defaults are expanded (`__INSTALL__` → install root) before use, so
  a fresh install without `vanguard init` can still start the CLI and the MCP
  server. Without the bundled `.tools`, the default profile falls back to the
  local OpenAI-compatible API, exactly as `init` writes it.
- An MCP server started with no `harness.toml` anywhere uses the packaged
  defaults with state in the data directory instead of failing to start.
- `VANGUARD_HOME` overrides the data directory, `VANGUARD_INSTALL` the install
  root (tests and unusual deployments).
- `doctor` warns when configuration or state sits inside an
  installer-managed tree, when `mcp` is missing, or when the default profile
  points at a missing executable.

### Packaging

- `harness.default.toml` and all four `vanguard-*` skills ship inside the
  wheel as `vanguard/assets/`.
- `python -m vanguard` works (`vanguard/__main__.py`).
- Version is single-sourced from `src/vanguard/__init__.py`
  (hatchling `[tool.hatch.version]`); `vanguard --version` exists.
- `--config` and `--debug` are accepted after the subcommand as well as
  before it.
- The startup menu no longer pretends `tools/demo.py` exists in a wheel.

### `vanguard connect`

- Preflight: `connect` refuses to register a server when the `mcp` package is
  missing, *before* modifying any client configuration.
- Installs **all** bundled `vanguard-*` skills, not only
  `vanguard-orchestrator`; conflicts are reported instead of silently
  half-applying.
- The registered server is pinned to the configuration that was used
  (`VANGUARD_CONFIG`), so the server cannot pick a different `harness.toml`
  than the CLI did.
- `connect check` explains a version/interpreter conflict and points at the
  exact command that shows the server's startup error.

### Approval gate

- New `vanguard/gate.py`. The gate is now derived from what the plan will
  actually execute: every acceptance check outside a read-only allowlist, every
  integration check (they run after the tasks), every sensitive path (`.git/`,
  `.github/`, `harness.toml`, `pyproject.toml`, lockfiles, `.env`, …) and every
  path escaping the project requires a human.
- `risk_review` written by the planner still adds a gate but can no longer
  remove one.
- `vanguard_run_task` / `vanguard_resume_task` return the full `approval`
  decision, and the plan summary lists every check command (previously only
  the number of checks was shown).

### Check execution

- Checks run with a minimal environment by default
  (`checks.inherit_env = false`); an allowlist keeps `PATH`, `TEMP`,
  `SYSTEMROOT` and similar only.
- Check output is redacted before it is written to `evidence/`, `state.json`
  or a repair prompt (`checks.redact_output`, `vanguard/redact.py`).
- Timeout: after `taskkill`, `p.wait(timeout=15)` plus a final `kill()`; the
  timeout contract can no longer hang forever.

### Windows correctness

- `client_sessions._git_root` decodes git output as UTF-8; a Cyrillic path no
  longer resolves to a different project.
- PID liveness uses `OpenProcess` + `GetExitCodeProcess` instead of
  `os.kill(pid, 0)` (which is not a no-op on Windows and reported dead PIDs as
  running).
- `storage.write_bytes` retries `os.replace` on `PermissionError`, so a
  polling reader cannot fail a run.
- `FileLock` no longer appends a byte per acquisition.

### Coordination

- `active_claims(refresh=False)` keeps the read-only MCP tool read-only.
- Claims of local processes that died are pruned immediately instead of after
  the lease expires.
- A failed lease heartbeat aborts integration instead of silently continuing
  without a lease.

## Install and test

```powershell
cd C:\Users\admin\Desktop\projects\vanguard-harness-fork
$env:UV_PROJECT_ENVIRONMENT=".venv"
uv sync --extra dev --extra clients --extra honcho
.venv\Scripts\python.exe -m pytest -q
uv build --wheel
.venv\Scripts\python.exe tools\verify_release.py --wheel dist\vanguard_harness-0.12.0-py3-none-any.whl
```

Install into a throwaway environment to test a clean machine:

```powershell
uv venv $env:TEMP\vanguard-test
uv pip install --python $env:TEMP\vanguard-test\Scripts\python.exe "dist\vanguard_harness-0.12.0-py3-none-any.whl[clients]"
$env:VANGUARD_HOME="$env:TEMP\vanguard-user\data"
& $env:TEMP\vanguard-test\Scripts\python.exe -m vanguard init
& $env:TEMP\vanguard-test\Scripts\python.exe -m vanguard doctor
& $env:TEMP\vanguard-test\Scripts\python.exe -m vanguard connect opencode
& $env:TEMP\vanguard-test\Scripts\python.exe -m vanguard connect check opencode
```

`vanguard init` writes to `%VANGUARD_HOME%\harness.toml`, which later runs
discover; the variable keeps the smoke test out of the real
`%LOCALAPPDATA%\vanguard`. `connect` still writes to `$env:USERPROFILE`, so set
that too when the client config must stay untouched.

To migrate an existing installation, copy its `harness.toml`, `.vanguard/` and
`memory.sqlite3` next to the new user configuration, or point
`--config`/`VANGUARD_CONFIG` at the old `harness.toml` so state stays where it
already is.

## Second pass (approval, version, Windows, release)

- New `vanguard/approvals.py` and `vanguard approve <task_id>`: a short-lived,
  single-use token (default 600 s) is bound to the reviewed plan hash and
  written next to the job. `vanguard_run_task` / `vanguard_resume_task` no
  longer accept `approved=true` alone when the derived gate requires a human.
- MCP handshake now reports the package version from `src/vanguard/__init__.py`
  (`serverInfo.version`), and `vanguard_project_status` returns
  `server_version` and `plan_schema`. `vanguard connect check` reports
  `version-mismatch` when a stale server answers.
- `vanguard run --dry-run` (and `resume --dry-run`) prints resolved check argv,
  writable paths, check environment mode and the approval decision without
  creating a worktree, run directory or worker.
- `storage.read_text` / `read_bytes` open files on Windows with
  `FILE_SHARE_DELETE`, so a polling reader does not block `os.replace`.
- PID liveness compares process creation time (`GetProcessTimes`) for worker
  records and coordination claims, closing the common PID-reuse gap.
- `vanguard[mcp]` extra alias added; all connect commands preflight both `mcp`
  and bundled skills before touching a client config.
- `tools/verify_release.py` checks single-source version, CLI `--version`,
  packaged assets and (with `--wheel`) wheel metadata and contents.

## Verification (16 December 2026)

Reviewed on the same Windows machine that exposed the original problems:
Windows 11, Python 3.12.10 (`uv` 0.13.7), pytest 9.2.0, `mcp` 1.30.0, Git for
Windows.

- `ruff check src tests tools` is clean.
- `pytest -q` reports 602 passed, 33 skipped (the second pass's 596/33 was
  reproduced first on its own tree, before the six extra regression tests added
  during this review).
- `uv build --wheel` followed by
  `python tools/verify_release.py --wheel dist/vanguard_harness-0.12.0-py3-none-any.whl`
  reports `ok: true`; the wheel metadata, `vanguard --version` and the package
  all say 0.12.0 and the bundled assets are present.
- The wheel was installed into an empty venv with the `[clients]` extra:
  `--version`, `init`, `paths`, `doctor`, `connect opencode` and
  `connect check opencode` all succeed; all four `vanguard-*` skills are
  installed. `VANGUARD_HOME` was a Cyrillic path.
- MCP stdio handshake from a directory with no configuration at all: the server
  reports `Vanguard Harness 0.12.0`, exposes 15 tools, uses packaged defaults
  and writes no state for read-only calls.
- Approval: for a high-risk plan, `vanguard_run_task(approved=true)` returns
  `approval_required` / `missing` and starts nothing. After
  `vanguard approve <task_id>` the next call launches once and deletes the
  token. An expired token reports `expired`, an edited plan fails the hash
  check, and a malformed file reports `malformed` instead of raising.
- `run --dry-run` creates no run directory; `resume --dry-run` prints resolved
  commands for an existing run.

Not covered by this verification: a real model call and a restarted chat
client (so the live MCP session still serves the old tool set until restart).
The non-Windows PID path was added later and is covered by the closure checks
below.

## Remaining risks (deliberately not papered over)

1. **The approval token is local, not cryptographic identity.** `vanguard approve`
   must be run by the human in a terminal, but a local process with filesystem
   access can still write the same file. The token blocks a model that only has
   the MCP tool argument; an OS dialog or signed out-of-process token would be
   stronger.
2. **Worktree isolation is not a sandbox.** Workers and checks can write
   anywhere the user account can write. Job Objects, a restricted token or a
   filesystem allowlist are the next step.
3. **Checks are arbitrary programs.** The allowlist in `gate.py` is a policy
   list, not a capability system; it must be reviewed when new tooling appears.
4. **Evidence is plain text.** Redaction is pattern-based; a secret in an
   unusual format can still reach `evidence/`. Treat that directory as
   sensitive.

## Release closure (16 December 2026)

- `tools/smoke_install.py` builds a clean virtual environment under a Cyrillic
  path, installs the selected wheel with `[clients]`, redirects home, config,
  state, `VANGUARD_HOME` and client config into a temporary directory, and
  runs `--version`, `init --force`, `paths`, `validate`, `doctor`,
  `connect opencode` and `connect check opencode`. The check asserts that the
  CLI comes from the new venv, all bundled skills are present, the MCP stdio
  handshake passes with the expected version, and read-only commands create no
  state. A planted dummy `opencode` executable makes the probe deterministic on
  machines without OpenCode installed.
- `.github/workflows/verify.yml` runs on `windows-latest` and `ubuntu-latest`:
  dependency sync, `ruff`, full `pytest`, wheel build, `verify_release.py
  --wheel` and `smoke_install.py --wheel`. It uses no secrets and has only
  read permissions. The workflow has not yet run on GitHub from this workspace.
- POSIX process identity now uses `/proc/<pid>/stat` field 22 on Linux and
  `ps -o lstart= -p <pid>` as a fallback on macOS/BSD. `process_alive` compares
  the recorded creation time on every platform, closing the PID-reuse gap on
  non-Windows systems. Parser, dispatch and liveness comparison are covered by
  unit tests; the real POSIX path is exercised by the Ubuntu CI job.

Local checks on this Windows machine: `ruff check src tests tools` is clean;
the full `pytest -q` reports 612 passed, 33 skipped; `verify_release.py
--wheel` reports `ok: true`; `smoke_install.py --wheel` reports `ok: true`
with all eight steps (`installed`, `version`, `init`, `paths`, `validate`,
`doctor`, `connect`, `mcp-handshake`).

## Suggested next steps

- Add one optional live-model case to the eval set that stays out of CI.
- Run the new CI workflow on a pushed branch and record its first green run.
