# Findings

## Options

* Contextual glyphs and ligatures can select forms based on adjacent letters. OpenType GPOS
  supports positioning and cursive attachment, while GSUB handles substitutions [C-004].
  This is predictable and local, but requires good glyph coverage.
* A published cursive synthesis method models letter shapes and interconnection strokes
  separately using B-splines [C-001]. This motivates tangent-aware joins in our SVG renderer.
* Recurrent sequence generation can condition online handwriting on text [C-002]. It needs
  suitable trajectory data for training and does not directly recover pen timing from scans.
* One-DM conditions image generation on a reference image [C-003]. It offers an image based
  alternative. Exact Cyrillic spelling, mathematics and local hardware performance remain
  unverified for this project.

## Decision

Keep vector output and exact source text. Sample actual curve geometry for attachment points,
estimate local tangents and use a cubic bridge only for short compatible gaps. Continue selecting
multiple observed forms. For adjacent lowercase letters, weight candidate forms by their estimated
entry and exit distance and direction, with a penalty for immediate repetition. The implementation
is a heuristic and cannot recover true pen order or
pressure from static scans. Compare renderings at the same size before adopting further changes.

## Local review

Rendered the same equation example at 28 points with a fixed seed before and after the change,
and inspected a second text. The contextual selection produced more continuous-looking strokes
in parts of the example. Some letters and words still look detached. The graph is drawn
separately as vector geometry. The private PDFs and sample banks remain outside the repository.

## Limits

No independent readability study was performed. The sample bank is small, contextual pair
statistics are approximate and the rendered examples do not establish generalization to all
Russian words. Neural alternatives were reviewed from publications and were not run locally.
