# Honcho versus SQLite comparison

The official Honcho sources describe a service with peers, sessions and messages, asynchronous
reasoning, semantic search, representations and prompt-ready context. The current Vanguard code
stores small evidence-backed facts in a project-scoped SQLite database and retrieves them with
deterministic substring/token matching. See [S-001]–[S-007].

Honcho adds the semantic capability Vanguard lacks, but it also adds a network/deployment boundary,
eventual consistency for derived representations, and a privacy/cost decision. The safe target is
Honcho-first semantic recall behind a local SQLite ledger/outbox. The local ledger decides whether a
fact is trusted and how it maps to evidence; Honcho only supplies a ranked or reasoned context hint.

No live Honcho request was made and no user/project content was uploaded during this research.
