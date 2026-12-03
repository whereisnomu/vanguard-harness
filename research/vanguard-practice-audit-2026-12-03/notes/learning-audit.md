# Learning loop audit

## Observed evidence

- `.vanguard/learning/a93e5cb7df421282/REPORT.json` was generated at `2026-12-02T22:30:33Z`. It counts five runs: two complete, three failed, zero paused/interrupted/running; three failed tasks and zero context rollovers. Its current `repeated_signals` array is empty.
- The same report includes one `pending_proposals` entry, `c1ecb91f290c9fd3`, created 2026-11-29 and last updated 2026-11-30. Its signal is `worker-or-integration` / `unknown`, with evidence from run IDs `029a1e80c9f6`, `03e3d1c19479`, and `aeb713e68223`.
- The linked run states show concrete failed task IDs: `backend-profile` in `.vanguard/runs/cbbc07c621db/state.json`, `visual-evaluation-loop` in `.vanguard/runs/e0bc1642caa4/state.json`, and `controller-evidence` in `.vanguard/runs/604535b9a625/state.json`. Their task-level failure events identify those same IDs; none identifies `unknown`.
- `src/vanguard/learning.py:131-144` filters journal failures to events with a task ID and only falls back to failed/paused task state when no task-level failures exist. Lines 168-200 create or update repeated-signal proposals; lines 204-218 list all existing proposals and define `pending_proposals` solely by `status == needs-human-review`. Lines 265-273 require each evidence task ID to map to the signal's task title before review.
- `tests/test_learning.py:105-147` seeds a legacy `unknown` proposal, verifies that refresh leaves its bytes unchanged, and expects it to remain in `pending_proposals`. This is intentional historical preservation. The spec also requires two independent runs for a new proposal and human approval before memory promotion (`docs/specs/self-evolving-learning.md`, “Контур обучения” and “Критерии приёмки”).

## Interpretation

The current report's empty `repeated_signals` describes the five current runs; the `unknown` item is a preserved historical proposal, not a current repeated signal. The event-filter fix is reflected in the code and regression test. However, the legacy item is still presented as pending even though its evidence task ID cannot map to a task title in the linked plans. **Inference from the review guard:** calling `review_learning` on it will fail the evidence/task-title check, so the proposal appears actionable but cannot be approved or rejected through the current flow. No review operation was attempted.

## Bounded next improvement

Keep historical proposal JSON and evidence unchanged, but make reviewability explicit in the report. Separate valid actionable proposals from legacy proposals whose evidence no longer validates; provide a human-only archive/dismiss action for the latter that never writes project memory.

Acceptance for a future change:

1. A seeded `unknown` legacy proposal remains byte-for-byte unchanged and appears in a clearly labeled historical/unreviewable section, not the actionable queue.
2. A valid repeated task proposal remains reviewable; only explicit approval writes memory, while rejection or historical dismissal writes none.
3. Refresh is idempotent, and project isolation checks remain intact.

No product files or learning data were changed, and no tests were run for this read-only audit.
