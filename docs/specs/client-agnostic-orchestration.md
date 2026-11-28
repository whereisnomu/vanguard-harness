# Client-agnostic Vanguard orchestration

Status: implementing, 28.11.2026.

## Goal

Make Vanguard's persistent research and development workflow available from Codex, OpenCode, and
other MCP/Agent Skills clients. The client's chat or terminal is the user interface. Vanguard owns
the durable plan, task graph, execution state, checkpoints, evidence, and project memory.

## User flow

1. Connect the client once; install the portable Vanguard skill and local stdio MCP server.
2. Open any Git project in the client and describe a result in ordinary language.
3. The agent inspects the project, prepares a saved specification and small dependency-aware plan,
   and reports the task ID and risk review.
4. Low/moderate-risk implementation runs through existing isolated workers and gates. A high-risk
   or unassessed plan waits for the user's approval in the chat.
5. A short status call reports progress. The process and checkpoints continue outside the chat
   context; a later client session can inspect or resume the same task by ID.
6. Research starts in `research/<slug>/` in the project Git repository and records sources, claims,
   synthesis, and the next checkpoint. Only reviewed proposals can enter the shared knowledge base.

## Interfaces

- MCP stdio server for chat clients; no exposed network port.
- `vanguard` CLI for terminal and automation use.
- One portable model-invoked skill for agent workflow instructions and client-specific setup notes.
- The existing desktop window remains an optional compatibility client; it is not the default path.

## MCP surface

- `vanguard_project_status(repo_path)`: read branch, HEAD, and working-tree cleanliness.
- `vanguard_list_tasks(repo_path, limit)`: list a bounded set of saved jobs for that repository.
- `vanguard_prepare_task(repo_path, request, profile)`: persist request, validated spec, task graph,
  risk review, and lifecycle manifest without starting workers.
- `vanguard_run_task(task_id, approved)`: start a detached, durable worker process. Require an
  explicit approval value for high or unassessed risk.
- `vanguard_task_status(task_id)`: return compact lifecycle/task state and paths to full evidence.
- `vanguard_resume_task(task_id, retry_failed)`: continue a saved run without replaying completed work.
- `vanguard_research_init/status/validate`: create and inspect project-local research workspaces.

Tool outputs are compact JSON. Long logs, source text, and full chat history stay in project/run files.
Tool arguments are treated as untrusted: validate project roots and task IDs, use argv subprocesses,
keep worktree and plan-hash gates, and do not accept arbitrary shell commands from the model.

## Approval and lifecycle

The original request authorizes ordinary project work. The planning agent performs a plan-quality
review before execution. A plan with `risk_review.risk` equal to `high` or `unassessed`, or with
`human_gate_required: true`, stops before worker launch and asks the user. The client can also apply
its normal tool approval policy to write-capable MCP calls.

Each run is a detached subprocess with its PID, bounded log path, and existing Vanguard state files
persisted below `.vanguard/`. Closing a client does not stop the worker. Status and resume read those
files; the conversation is not the source of truth.

## Acceptance

- Codex connects through its supported local MCP configuration and sees the same skill from the
  user-level Agent Skills directory.
- OpenCode connects through its global stdio MCP configuration and loads the portable skill.
- MCP tool catalog and in-memory tool calls pass tests; write tools use bounded, validated inputs.
- A deterministic fixture plan persists, launches a detached fake worker, reports state, and resumes
  without a model call.
- Full regression suite, Ruff, client configuration idempotence, and template archive CRC pass.
- README explains one-time setup and the ordinary chat/CLI flow without asking the user to type
  PowerShell commands for routine work.

## Boundaries

MCP availability does not grant the server permissions beyond the local process account. Git
worktrees isolate changes from the original checkout but are not an OS sandbox. Research browsing
uses the client's available source tools; the MCP server only persists and validates the evidence.
The client owns voice capture and dictation; Vanguard receives the resulting text. Local Whisper
remains available as an optional device-local utility.
