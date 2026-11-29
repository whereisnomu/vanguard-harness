# Synthesis

## Executive conclusion

Honcho is a better semantic memory engine than the current Vanguard SQLite lookup: its official
model includes peers, sessions, background reasoning, representations and search/context APIs.
SQLite remains better as the local control-plane ledger because Vanguard needs deterministic
project scoping, an evidence pointer for every fact, offline operation and a durable recovery
path. The implementation target is therefore not replacement but a split of authority:

```text
run artifacts / evidence = source of truth
SQLite = verified fact ledger + outbox + audit + offline cache
Honcho = primary semantic recall and representation service
```

## Comparison

| Dimension | SQLite today | Honcho | Decision |
|---|---|---|---|
| Retrieval | deterministic substring/token cues | semantic search, representations and reasoning | Honcho-first read, local fallback |
| Traceability | direct fact → evidence pointer | derived context needs local fact identity | SQLite ledger remains authoritative |
| Reliability | local and offline | remote or self-hosted, async background processing | write locally first; bounded delivery/retry |
| Privacy | stays on machine | hosted mode sends selected messages; self-host is possible | explicit export policy and redaction |
| Cost | local-only | reasoning/service cost depends on deployment | no automatic raw-log replication |
| Latency | predictable local lookup | network plus eventual reasoning | cache/representation and degraded status |
| Recovery | atomic local state | remote sync may be uncertain | idempotency key + outbox + reconciliation |

The table is an engineering interpretation based on [C-001]–[C-008], not a live benchmark.
Pricing, latency and hosted-service availability remain unmeasured in this study.

## Proposed safe automation

1. Record a verified fact and its stable evidence ID in SQLite in one local transaction.
2. Add an outbox item containing only approved, redacted semantic content and the opaque evidence
   ID; never enqueue raw journals, prompts, secrets or repository dumps.
3. Deliver to a project-derived Honcho workspace and a stable Vanguard peer/session identity.
4. Mark delivery `sent`, `uncertain` or `retryable`; do not blindly repeat an uncertain send.
5. Read Honcho first when the project has explicit network permission and the request is within
   the configured scope. Accept the result only as semantic context, then join it to local
   verified facts; otherwise use SQLite and expose `degraded` status.
6. Provide `memory status`, `memory flush --dry-run`, `memory flush`, `memory retry`, and
   `memory migrate --dry-run`; real external writes require a separate operator action.

## Open questions

- Which Honcho SDK version and response metadata are stable enough for idempotency and provenance
  without relying on undocumented fields?
- Should the default deployment be managed Honcho or a self-hosted local Honcho endpoint?
- What exact project/user peer model should be used when multiple operators share one repository?
