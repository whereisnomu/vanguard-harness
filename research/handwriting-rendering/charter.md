# Handwriting rendering

## Question
How can the existing local SVG renderer produce more readable, natural connected writing?

## Scope
Compare contextual glyphs, stroke models, sequence models and image diffusion. Improve the local
renderer using existing private samples. Evaluate on the same text and inspect generated pages.

## Exclusions
No automatic upload or model training on private scans. A user may explicitly authorize image generation from a selected reference. No automatic publication.
Research papers are evidence of methods, not proof of performance on this user's Cyrillic.
## Completion
Source linked synthesis, working local change, visual comparison and documented limitations.

## Updated scope — 2026-12-19

Prioritize readable, larger Cyrillic writing and graph annotations. Inspect the user's reported
cases «джоулях», «постоянную», the join ля, and the descender of у. Compare multiple distinct
forms per letter, including neat, quick and angular forms, while preserving letter identity.
Investigate correlated variation across words and lines, including a bounded optional model
of changing writing pace. Treat fatigue effects as a hypothesis unless supported by evidence.

Acceptance requires page-size inspection, exact text preservation, readable graph captions,
repeatable seeds, and saved comparisons. Evaluate unfamiliar words and report source overlap.
Keep private datasets outside Git. Use only a selected reference for explicitly authorized image generation.
