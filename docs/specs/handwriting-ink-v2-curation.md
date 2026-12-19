# Local handwriting corpus and held-out evaluation

Task `private-corpus`; reviewed specification SHA-256:
`c19354c84350ee50602fea390143f6ae1f3aedf6c326c0ab9470c1cb09f91794`.

This is an opt-in Python API from the source checkout. It uses only the standard library,
reads the manifest and sample bytes, and never writes artifacts, invokes the renderer, or
uses a network service. The installed CLI is unchanged. The tests use only synthetic data.

## Enroll authorized samples

1. A human obtains and records authorization for the intended local use, checks the retention
   and deletion terms, and excludes unapproved or identifying material where possible. Do not
   give an agent the scans, transcriptions, identity lookup table, or detailed results.
2. Choose a dedicated, local, non-synced directory outside all checkouts and worktrees. Keep
   scans, the identity lookup (if needed), labels, the manifest, split lock, predictions, renders,
   and detailed reports outside the checkout. Do not upload any of those artifacts, including to
   cloud backup, model services, issue trackers, or chat. Restrict access using existing local
   storage controls. Do not rely on `.gitignore`.
3. Assign opaque pseudonyms: use the same writer ID across sessions, and a globally unique
   capture-session ID reused for all samples from that session, even if it includes multiple
   writers. Never substitute per-sample grouping IDs when the writer or session is unknown;
   establish a conservative shared group or exclude the sample. Review sources and labels; remove
   near-duplicates and crops from shared originals, or keep related examples in the same group.

Example `manifest.json` (UTF-8; entries and file names are synthetic):

```json
{
  "version": 1,
  "samples": [
    {"id":"s1", "writer_id":"w1", "session_id":"c1", "path":"scans/s1.png", "expected":"x = 2"},
    {"id":"s2", "writer_id":"w2", "session_id":"c2", "path":"scans/s2.png", "expected":"y = 3"}
  ]
}
```

Each sample ID must be unique. IDs use 1–64 ASCII letters, digits, underscores, or hyphens;
never use real names or identifiers. `expected` is a nonblank string. The manifest name and
sample paths are relative to the designated root, use `/` separators, and use portable path
components (ASCII letters, digits, `_`, `-`, and `.`; start with a letter, digit, or `_`, no
trailing dots or reserved device names). Absolute paths, traversal, escapes through symlinks,
checkout paths, and non-regular or hard-linked files are rejected. Use a trusted directory tree
that is not concurrently modified. Path validation is not a sandbox and cannot identify all
mapped, mounted, or synchronized storage; the operator is responsible for that boundary.

## Lock before tuning

Start local Python from the checkout root and import the API:

```python
from handwriting_ink_v2.curation import load_manifest, make_split, validate_split, score_holdout

corpus = load_manifest(private_root)  # Existing external directory chosen by the operator.
lock = make_split(corpus, seed=19, holdout_fraction=0.2)
```

Predeclare the seed, requested fraction, and exact-match policy before inspecting results.
The fraction applies to independent writer/session groups, not sample counts; the group count
rounds to the nearest integer (ties up) and is constrained to leave both splits nonempty.
Groups include transitive connections: sharing a writer, a session or identical file content links samples.
For a single writer, this policy cannot produce an independent holdout even with multiple sessions.
Use a separately designed, explicitly session-held-out evaluation if that is the intended question.
Such an evaluation measures within-writer generalization and requires its own split policy.
Membership is deterministic for the same seed and group IDs, independent of manifest row order.
The split rejects byte-identical samples on opposite sides, even under different names. Do not
reroll the seed to hide duplicates; resolve and document the enrollment issue before tuning.
File hashes do not detect rescans, re-encoding, cropped overlap, or mislabeled groups.

Review assignment coverage and leakage, then save the returned JSON-compatible lock externally
with the seed, fraction, date, and evaluation protocol in operator notes. Retain an unchanged
reference copy under evaluator control. The lock contains a version, corpus fingerprint, and
`tuning_ids`/`holdout_ids` lists; the fingerprint covers labels, grouping, paths, and sample
bytes. It detects corpus changes but does not stop someone from replacing the lock itself.
Give the tuning process only tuning material. Keep held-out scans and labels with the evaluator
until the candidate and evaluation procedure are frozen. Do not tune from holdout results; a
follow-up tuned from those results needs a separately locked, untouched holdout.

## Score locally

Reload the manifest from disk, restore the saved `lock`, and validate it before inference.
Supply `predictions` as a mapping from holdout sample IDs to observed strings generated locally;
reject duplicate IDs before converting predictor output to a mapping. Never use the expected
labels to generate predictions. Reload the manifest again before scoring if it could have
changed since validation:

```python
corpus = load_manifest(private_root)
validate_split(corpus, lock)
# Load candidate predictions locally as {sample_id: observed_text}.
report = score_holdout(corpus, lock, predictions)
```

The report keeps `holdout_count`, `prediction_count` (all supplied), `compared_count`,
`exact_match_count`, and `exact_match_rate = exact_match_count / holdout_count`. Equality is
literal: no normalization of whitespace, Unicode, or equivalent math. Missing predictions
stay in the denominator. Out-of-holdout IDs (including tuning IDs) do not count as comparisons.
`missing_ids`, `unexpected_ids`, and `mismatched_ids` are local diagnostics. Missing or unexpected
IDs make the report `incomplete`; `complete` means coverage only, not a correctness pass or a
legibility measurement. No private quality claim follows from synthetic fixtures.

## Sharing gate

Default: share nothing. Only a human with authority may explicitly approve a specific,
reviewed aggregate for a named audience and purpose. Candidates are corpus-wide numerator and
denominator, coverage counts, protocol and limitations, with counts suppressed or pooled when a
small cohort or differencing could expose an individual. Never share IDs, paths, file hashes or
fingerprints, splits, labels, scans, renders, predictions, or per-sample/group results.

Synthetic acceptance check from the checkout root:

```text
python -m unittest discover -s tests -p test_ink_v2_curation.py
```
