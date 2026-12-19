# Findings

## Shape and writing scenarios, 2026-12-19

The writer asked for changes to letter construction and transitions with less
dependence on text width. Local photo regions were manually labeled and traced.
Only generic headings, digits and selected letters were included. The photo
provided six distinct letter labels for conservative proportion calibration.
The resulting synthetic bank has separate cursive and print constructions.
The source photo and private banks remain outside the repository.

The renderer changes curvature and corners without deliberate horizontal
scaling and exposes a separate join timeline. The writing scenarios are
explicit simulations. A static image cannot establish pressure or timing, and
graphological personality inference lacks support in the reviewed study [C-029].
Separate modeling of letters and joins motivates the design [C-030].
DiffusionPen is a possible image-based research alternative [C-028]; it has not
been run or validated on this writer's Cyrillic samples. BoundInk is also a
research proposal, with a revised title on arXiv [S-030].

The fixed-seed comparison shows observed, synthetic cursive, print and mixed
forms. Human evaluation of legibility and personal similarity remains open.
Capitals share one synthetic construction across families. The local SVG
implementation is geometric.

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

## Follow-up

The new source review supports modeling neighboring forms and connections together [C-005],
using structural stroke segments [C-006], and treating size, slant and spacing separately
[C-010]. Russian recognition research supports studying composed Cyrillic samples but does not
establish personal likeness [C-007]. Sketch rendering can affect geometric judgments [C-008].
Sampled stroke offsets offer a way to vary line appearance [C-009].

The renderer now samples a sequence of forms jointly using forward filtering and backward sampling. Neighboring entry and exit geometry influences each choice. The procedure retains variation using a seeded random generator. This is a local heuristic inspired
by joint modeling of forms and connections [C-005]. Graph traces preserve mathematical anchors
and sample the line profile along the full stroke.

The renderer now prefers observed word forms, penalizes automatically segmented groups,
adjusts nearby entry and exit points within bounds, and draws compatible joins. Graphs use
handwritten labels and pen outlines with optional measured line profiles. These are geometric
heuristics rather than a trained trajectory model. Local evaluation and limitations are in
`notes/local-evaluation.md`.

## Spacing and ink review

Haines et al. separate glyph selection, spacing, ligatures and texture [C-011]. The local
renderer now jointly adjusts neighboring positions within bounded shifts and follows the
drawn axis when placing ticks. Line profiles can carry normalized darkness. A narrow core
and lighter edge approximate ink deposition. Static vectorization cannot recover pen order
[C-012]. The approximation requires visual review.

## Current rendering review

The optional phrase bank retains adjacent observed words and their spacing. The renderer uses
a matching phrase when available and falls back to word and letter forms for other text.
The graph uses bounded slow bends and measured cross sections. Binary width is sensitive
to digitization [C-014]. The local comparison and its limitations are recorded in
`notes/local-evaluation.md`.

## Synthetic dataset

The local workflow now stores generated outline variations, connected pairs and
document-specific phrases in separate compressed SVG banks. Observed forms remain
available and take priority over generated pairs. The renderer exports PNG pages using
the same geometry as PDF. Evaluation and limitations are recorded in
`notes/local-evaluation.md`.

## Generated variations

Chen et al. model neighboring characters and synthesize missing connections [C-015].
Their examples use ASCII words. Dai et al. distinguish writer and character styles in
online Chinese handwriting [C-016]. Neither study validates our Cyrillic results.
The local implementation uses bounded outline deformation and geometric joins.
It stores generated variants separately, prioritizes observed pairs, and creates phrases
from the document. These choices preserve labels and allow repeatable rendering.

## Licensed reference supplements

Marck Script, Bad Script and Caveat provide varied Cyrillic forms under the SIL OFL.
A local contour comparison selects close forms as low-priority alternatives. They remain
separate from observed forms and carry provenance and license text. The comparison
is in-sample and cannot establish writer identity. Boundary observations now inform
whether to attempt a join, and geometry can reject it. See `notes/local-evaluation.md`.

Izvod describes context buckets with broader fallback and entry/exit classes [C-017].
Its compiled font was not available in the repository tree inspected, so no shapes from
it were added. The project warns against publishing identifiable schoolwork samples.

## Carnot diagram and additional comparison

The renderer can append a normalized ideal-gas Carnot p–V diagram. Its numerical closure
and process invariants are tested. The curves are illustrative and do not establish personal
handwriting similarity. A trial with more partially aligned fragments and trials with slant
adjustment were rejected after local comparisons. See `notes/local-evaluation.md`.

## Contextual contacts and bounded variation

The updated bank adds ten synthetic alternatives per available Cyrillic letter, with optional
licensed cursive and print-like references. Observed forms remain preferred. Word proportions
are corrected within a bounded range. A short alternative contact can be tried when the
first outline contact fails. Its intersection check is approximate. Line-level variation is
optional and does not infer a writer's fatigue.

Research on anticipatory handwriting and prolonged writing supports testing contextual and
time-varying behavior. It does not determine the parameters for this writer. Russian teaching
materials distinguish upper and lower connections. The renderer still cannot recover the
original pen trajectories from filled outlines. See the two research reviews and
notes/local-evaluation.md for experiments, limitations and the remaining human review.

## Image-generated specimens and graph ink

Context-dependent forms and ligatures are used in professional type design [C-025].
Digital-ink models can separate style and content [C-024]. Neither source establishes
writer similarity for generated Cyrillic. A separately marked synthetic bank can now
supply connected words, pairs, capitals and mathematical symbols. Connected groups are
fitted to the personal bank with bounded scaling. The renderer avoids immediate repeats
when alternative specimens exist.

Long diagram strokes now have a variable-width edge and ink core. The Carnot curves
retain exact state anchors with bounded deviations. The image-generated chart is an
illustration and requires independent checking. Private reference scans and generated
specimens remain outside Git. Human assessment of legibility and similarity is pending.

## Scan texture and descriptive measurements

The scan effect models mild spatial illumination, grain and ink-density variation.
Kanungo et al. distinguish optical degradation from page deformation [C-026].
ShabbyPages demonstrates reproducible synthetic degradation for document images
[C-027]. The current implementation is a lightweight approximation and has not
been fitted to a scanner or validated for writer identity.

The local report measures ink darkness, edge fraction, occupied-tile density
variation and approximate baseline residual and slope. Page content, resolution
and threshold affect these values. They cannot establish actual pen force.
Word enlargement is bounded and repeated capital Т prefers a distinct available
outline. Human review of the rendered page remains necessary.
