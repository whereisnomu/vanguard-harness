# Vanguard fast browser benchmark

The benchmark uses a deterministic local registration form served on an ephemeral `127.0.0.1` port.
It compares two ways to complete the same form:

- `screenshot-sequential`: five browser tool calls, with a screenshot after each stage;
- `accessible-batch`: one browser tool call with exact accessible labels and names, followed by one final snapshot.

Run `python tools/fast-browser-setup.py setup` once, then run from the Vanguard root:

```powershell
.venv/Scripts/python.exe tools/benchmark-fast-browser.py --trials 3
```

Each trial starts an isolated MCP/Edge session, makes one unmeasured inspect call to exclude tool and
browser startup, then measures the workflow. The modes alternate order between trials. The output reports median wall
latency, browser-reported action time, MCP tool calls, screenshot count, accessibility snapshots, response
bytes, and relative tool-call reduction.

This is a controlled browser-layer comparison. It excludes Codex/LLM inference and uses the same adapter
for both modes, so it does not measure the end-to-end Codex default computer-use route. Screenshot decoding,
model reasoning, and remote websites are outside this fixture. Report those limits alongside any measured
speedup. `docs/fast-browser-release.md` records the environment and latest coordinator-run results.
