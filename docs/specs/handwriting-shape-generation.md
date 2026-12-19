# Handwriting shape generation

## Controls

`--natural-ink` enables the writing model. `--care-level` controls variation
and the default curvature. `--roundness 0..100` overrides curvature independently.
It adjusts curve handles, corners and local diagonals while retaining the glyph
advance. The readability guard may still adjust a word's size. `--shape-map`
supplies a smooth timeline of `roundness` and `joins`, both in 0..1. Joins are
probabilities for eligible adjacent letters. A shape map and `--roundness` are
mutually exclusive. `--slant-map` controls additional slant separately.

`ink-writing-map` creates a repeatable scenario with `care`, `energy`,
`roundness` and `joins` at each point. Pass the same JSON file to `--mood-map`
and `--shape-map`. Presets describe simulated writing conditions. They do not
measure a person's emotions, personality or handedness.

```text
vanguard document ink-writing-map --preset variable --seed 42 --output scenario.json
vanguard document handwriting text.json --glyphs bank.svg --style style.svg --natural-ink --mood-map scenario.json --shape-map scenario.json --output notes --format pdf png
```

## Explicit writing states

`ink-state-map` compiles an authored timeline of attention, haste, fatigue and
tension into care, energy, curvature, joins and slant. Each input dimension is
in 0..1. The mapping is an editable design heuristic. It cannot infer a real
writer's emotions from a scan. Presets illustrate possible styles and require
visual review. Direction offsets are relative to the supplied style, so left-
handed writing can use the writer's actual baseline style and explicit offsets.

```text
vanguard document ink-state-map --preset variable --output state.json
vanguard document handwriting text.json --glyphs bank.svg --style style.svg --natural-ink --mood-map state.json --shape-map state.json --slant-map state.json --output notes --format pdf png
```

For a custom schedule use `--states input.json` with an array, or an object
containing `points`. Provide increasing `at` values from 0 to 1 and all four
dimensions at each point. Available presets are `calm`, `focused`, `rushed`,
`tired` and `variable`. The compiler preserves input values in its output so
the assumptions can be inspected and edited.

## Local photo samples

`ink-photo-bank` traces manually labeled boxes in a photo. Boxes use pixel
coordinates after the requested rotation. Keep the image and manifest local.
Use only regions you intend to include. Inspect the resulting outlines for
neighboring strokes, ruling lines and incorrect labels. A photo cannot recover
the order, speed or physical pressure of pen movements.

```json
{"samples": [{"text": "о", "box": [20, 30, 55, 65], "height": 30, "descent": 0}]}
```

```text
vanguard document ink-photo-bank photo.png samples.json --rotation 90 --ink blue --output photo.svg
vanguard document ink-shape-bank photo.svg --levels 0 25 50 75 100 --output shapes.svgz
```

`ink-shape-bank` generates synthetic curvature variants of source letters and
words. Its output retains a source hash and roundness labels. Use an extra bank
for observed samples, and keep generated samples distinguishable in your files.

## Letter construction

`ink-stroke-bank` creates editable synthetic Cyrillic constructions from pen
centerlines. It fits proportions to the source bank and can blend measurements
from reviewed photo letters with `--calibration-bank`. `cursive` and `print`
use different constructions for lowercase letters. Capitals currently share
the same construction. `mixed` retains observed forms and adds both families.
Mixed rendering gives source forms greater sampling weight when available.
These are synthetic alternatives and have not been independently validated as
the writer's own letterforms.

```text
vanguard document ink-stroke-bank bank.svg --calibration-bank photo.svg --variants 2 --seed 42 --output strokes.svgz
vanguard document ink-letterform-sheet --text "Разность энергий и температура" --glyphs bank.svg --style style.svg --stroke-bank strokes.svgz --output comparison
vanguard document handwriting text.json --glyphs bank.svg --style style.svg --extra-glyphs photo.svg --natural-ink --stroke-bank strokes.svgz --letterform mixed --output notes --format pdf png
```

The comparison sheet uses a fixed seed and care level. Review legibility and
connections at the intended output size. Synthetic forms can be less faithful
than observed samples. No personal photos or generated private banks belong in
the repository.

## Geometry analysis

`ink-bank-report bank.svgz` prints a local JSON report of per-label form counts,
exact path-set duplicates, and median and median absolute deviation of ink
width, height and descent. Values use SVG units. Distinct paths can still look
alike. The report cannot establish authorship, emotion or physical pressure.
For raster measurements use `ink-metrics` and `ink-slant`.

## Evidence and limits

- [Learning-based cursive handwriting synthesis](https://thfl.tsinghua.edu.cn/en/info/1162/1417.htm) models letters and joining strokes separately.
- [DiffusionPen](https://arxiv.org/abs/2409.06065) studies style-conditioned image generation. It is not integrated here.
- [BoundInk](https://arxiv.org/abs/2604.02103), revised from CASHG, is a research proposal for context-aware trajectories. Its model is not integrated here.
- [Dazzi and Pedrabissi](https://doi.org/10.2466/PR0.105.F.1255-1268) found no evidence validating graphology as a personality measure. Scenario controls are explicit simulations.
