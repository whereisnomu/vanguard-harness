# Batch: OSINT verification, vision evidence and research evaluation

## Screening

Queries run 2026-11-29: `site:firstdraftnews.org verification guide source verification reverse image search`;
`site:bellingcat.com verification geolocation chronolocation`; `site:nist.gov AI RMF uncertainty
provenance`; `site:openai.com research deep research agents evaluation citations`. First Draft and
Bellingcat were retained as practical verification training with explicit scope limits. NIST and
OpenAI sources were retained for governance/evaluation guidance. No source was treated as permission
to identify or track private people.

## Observations

- First Draft's visual checklist asks whether the original version, source/capture identity, place,
  time and reason for capture are known; missing metadata or anonymous provenance are uncertainty
  signals that call for more checks, not a definitive verdict [S-008].
- Bellingcat's workflow combines reverse-image checks with geolocation, chronolocation and source
  motivation/context; an earlier online use can falsify a claimed event date [S-009].
- NIST AI RMF organizes risk work as Govern, Map, Measure and Manage, and connects uncertainty,
  transparency and provenance to accountable operation [S-010].
- OpenAI Academy recommends specifying goal, scope, timeframe and output, then reviewing key claims
  and citations; its advice matches the research workspace's outline -> evidence -> validation loop
  [S-011].
- A TREC retrieval study reports improved recall/ranking for contextual query expansion with
  pseudo-relevance feedback, but this is a study-specific result and should remain an experiment
  behind a local baseline [S-012].
- OpenAI's system card evaluates safety and personal-data risks separately from task performance,
  supporting a separate safety gate for OSINT workflows [S-013].

## Engineering interpretation

Treat visual evidence as a typed observation with `asset`, `capture/source`, `time`, `place`,
`transformation/provenance`, `checks`, `counterevidence` and `confidence`; never turn OCR, EXIF,
reverse search or a model's visual guess into a verified fact without corroboration. Treat query
expansion as a bounded branch that must record the parent query and retrieval result that motivated it.
Add an explicit safety review before a task can move from public-source verification to any action
involving personal data.

## Limits

These guides are instructional and do not prove agent performance. C2PA-like signatures and metadata
can be absent, incomplete or scoped to an asset; they are provenance signals, not a complete truth
oracle. Query expansion can increase recall while increasing noise; benchmark it per task family.
