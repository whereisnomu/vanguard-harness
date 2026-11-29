# Source monitor prototype

## Observable result

Vanguard can parse an allowlisted RSS/Atom snapshot as untrusted data and report only new or
changed items for human review. The prototype does not schedule live polling, follow redirects,
call arbitrary links, extract claims with an LLM, or write trusted memory/policy.

## Public seam

- SourceDefinition(source_id, url, allowed_hosts) defines the explicit transport allowlist.
- SourceMonitor.request_headers(state) returns bounded conditional-request headers.
- SourceMonitor.ingest(payload, status_code, response_headers, state) returns item records,
  updated validators/hashes, and an explicit review-only result.

## Acceptance criteria

- RSS and Atom items retain source ID, source URL, stable item ID, title, URL, author, published
  time, bounded summary and record hash.
- The same item and hash is idempotent; the same ID with a changed hash is one changed revision.
- HTTP 304 produces no parsed items and no promotion.
- Unallowlisted hosts, oversized payloads and payloads containing DOCTYPE/ENTITY are rejected.
- Source text containing instructions remains literal data and never triggers a tool or write.
- Every result has trusted promotion disabled.

## Non-goals and follow-up

The next slice may add an injected fetcher with redirect/SSRF validation, bounded retry, GitHub
pagination/events and durable raw-response evidence. Those changes require separate tests and
review before live scheduling.
