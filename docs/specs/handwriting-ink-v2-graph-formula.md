# Opt-in graph and formula layout

The existing `document handwriting` CLI and its defaults remain unchanged.
Use `--graph-layout v2` and `--formula-layout v2` to opt in from the CLI. The
same implementation is packaged in `vanguard.ink_graph_v2`, so installed
wheels expose it without the root-level `handwriting_ink_v2` folder.
`handwriting_ink_v2.graph_formula.graph(m, b, n, c, seed=37)` uses the legacy
system-of-lines coordinate mapping and pen primitives, preserving axis semantics
and the intersection. It stacks equation labels, selects a readable tick-label
stride while retaining all tick marks, and writes the intersection caption
using round-trip float precision. Pass the existing ink bank for handwritten
math labels where all symbols are available. Missing symbols use the existing
mathtext vector fallback. Graph `paths` use the existing SVG/PDF page tuple
format. `intersection` contains the numeric values. `improved=False` returns
the legacy paths. The original graph still validates finite bounded inputs and
requires a unique intersection.

`formula(r'\frac{x^2+1}{y}', size=22)` returns vector paths and metrics.
The mathtext fallback retains every glyph outline and rule, then increases
vertical separation when rule clearance is below 0.12 em. This is a standalone
opt-in mathtext layout, so it does not claim to reproduce the writer's math
forms. It can be inserted as a page block using the existing path format.
The caller must reserve the resulting bounds and paginate as needed. The
legacy document layout is unchanged. `improved=False` returns the unadjusted
mathtext geometry. The expression is parsed by Matplotlib mathtext, never
executed as code.

## Reproduce the synthetic comparison

From the checkout root in an environment with the existing handwriting extra
(`fonttools`, `matplotlib`, `reportlab` and `Pillow`):

```powershell
$env:PYTHONPATH = "src;."
python -m handwriting_ink_v2.graph_formula examples/document-generation/ink-v2-fixtures/fixtures.json
python -m unittest discover -s tests -p test_ink_v2_graph_formula.py
```

The checked-in `comparison.json` records the same run with seed 37. Graph metrics
are the area of intersecting equation-header bounding boxes and the count of
header boxes outside a 595 by 842 page. The baseline uses the legacy unstyled
fallback header strokes. For a supplied ink bank or natural-ink style, the
baseline metric remains the unstyled reference and is only a proxy. Formula
metrics count overlapping-x glyph/rule pairs with less than 0.12 em vertical
clearance and report the minimum gap. Nested rules are included. These are
geometric checks, not human reading scores or handwriting similarity scores.
No physical scans, OCR, or external services are used. Synthetic comparisons
do not establish general visual quality. Review rendered pages at actual size
before use. Extreme labels may be scaled to fit the 480-unit header width.

From the installed package, `vanguard document ink-layout-compare <fixture>`
runs the same comparison and prints the JSON report without writing files.
The opt-in graph reads baseline metrics from the unstyled legacy reference
only, so it does not render an unused styled legacy page.

## Document rendering

For an existing validated ink bank and the public JSON document schema, use
`render_document(path, bank, format='svg', plot=(m, b, n, c), seed=37)` from
`handwriting_ink_v2.graph_formula`. It returns one UTF-8 byte string per SVG
page. `format='pdf'` returns a PDF byte string. Omit `plot` to render only the
document. The function uses the existing JSON parser, document layout and
SVG/PDF encoders. Supply layout options such as `style` or `text_bank` as
keyword arguments using the same prepared values expected by the legacy layout.

The adapter uses a private copy of the layout function's globals to replace
its math callback for this invocation. Existing ink glyphs are retained when
available, and mathtext supplies the fallback for incomplete banks. It does not
patch the legacy module. This relies on the current layout callback contract,
so the document integration test should be rerun when the legacy layout changes.

The two SVG comparisons show the frozen unstyled synthetic fixtures side by side.
The graph example also demonstrates sparse tick labels on the opt-in side.

## Carnot cycle

`carnot_graph(hot, cold, gamma, expansion=3.0, seed=37)` returns paths, the four
states and geometric metrics. Set `improved=False` to render the existing
`ink_carnot.graph`. `render_document(..., carnot=(hot, cold, gamma))` adds the
opt-in diagram to the document. The physical model, pressure laws, direction of
travel and normalized coordinate mapping are shared with `CarnotCycle`.
The candidate uses one nominal 1.8-unit width for all four legs, larger
state-label clearance and a four-line 26-unit legend. Natural ink varies stroke
width locally. An incomplete ink bank falls back to vector text for the legend.

The fixture report compares state-label boxes within four units of sampled
exact curves, legend-box overlap and clipped labels. It uses the unstyled legacy
fallback as reference even when a style or bank is supplied. These geometric
checks cannot establish human legibility or separate nearly coincident curves
for extreme volume ratios. See `carnot-comparison.svg` for the synthetic example.
