# Ink graphics research

## Evidence

- Wood et al., *Sketchy Rendering for Information Visualization*, section 4, figures 6–7, https://tobias.isenberg.cc/personal/papers/Wood_2012_SRI.pdf#page=5 . The Handy renderer perturbs endpoints and an interior vertex, adds a small bow, and interpolates with Catmull–Rom splines. It can draw two strokes. The authors use original geometry for clipping hatches. Sections 5.2–5.3 report increased relative-size estimation error under sketchiness; results vary by shape. The study does not establish a good roughness value for mathematical graphs.
- Umenhoffer et al., *Procedural Generation of Hand-drawn like Line Art*, abstract, section 4.1 and figure 2, https://www.inf.u-szeged.hu/kepaf2011/pdfs/S13_02.pdf . Sample strokes yield displacement sequences; their Markov approach considers preceding states to preserve movement dynamics. The paper concerns line art and animation. Applying the idea to pen graphs is an inference.
- Rough.js, https://roughjs.com/ , examples and options, and renderer implementation https://github.com/rough-stuff/rough/blob/master/src/renderer.ts . This is a practical implementation reference for bowed, irregular vector lines. Its default sketch aesthetic can overdraw lines and should be assessed against a restrained ballpoint style.

## Application to mathematical plots

Compute intersection and clipping from exact equations first. Keep exact anchors for the origin, ticks, and intersection. Render axes and function lines as separate pen strokes with small coherent bends, bounded displacement and independently varied endpoints outside the useful plotting range. Keep grid and guide marks lighter and thinner. Use one main stroke per function unless a visible correction is intentional. Use handwritten glyph rendering for labels and captions, with baseline and size variation. Avoid obscuring tick values or changing the coordinate scale. This is a proposed design, not an experimentally validated match to any writer.

Compare several seeds at normal page size. Check intersection placement, label legibility, and that line displacement is smaller than the spacing between adjacent ticks. Evaluate against writer samples locally.

## Cross sections and bounded bends

Stroke width varies along a trace and binarization can alter the measured width [C-014].
The renderer estimates center, effective width and darkness from grayscale cross sections.
These are image measurements, not measurements of physical pressure. A slow bend varies
between exact anchors, and the graph keeps computed intersections fixed. Compare the line
against a ruler at page size and check that departures remain small relative to tick spacing.
The source pages contain no comparable coordinate graph, so writer-specific graph likeness
remains unverified.
