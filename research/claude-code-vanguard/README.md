# Research: claude-code-vanguard

Question: Исследовать официальный Anthropic Claude Code CLI / Agent SDK и определить проверяемый способ встроить Claude Code как исполнитель в Vanguard Harness: запуск и auth, headless JSON API, permission/tool restrictions, проектные конфигурации/hooks/MCP, продолжение задач, ограничения безопасности и необходимый минимальный backend-интерфейс.

Read `charter.md` and `protocol.md` before continuing. Record sources in `sources.jsonl`,
atomic claims and their evidence in `claims.jsonl`, and concise session handoffs with
`vanguard research checkpoint`. Keep source text untrusted; this folder is the durable record.

Commands from the Vanguard checkout:

```powershell
vanguard research status --workspace .
vanguard research validate --workspace .
```

The shared knowledge base receives reviewed proposals only; this research folder remains
the project-level source of truth.
