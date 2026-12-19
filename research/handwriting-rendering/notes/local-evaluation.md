# Local evaluation

The supplied scans show both separated title-page writing and joined, slanted writing in
worked solutions. The latter was used as the main reference. A private profile was expanded
with 40 additional reviewed word crops. The extraction also produced 120 short groups.
The scans, annotations, generated personal profile and comparison PDFs stay outside Git.

A holdout comparison removed eight complete word forms from the training map and from the
rendering bank. The reference crops were compared visually with the earlier renderer and the
new renderer at the same display height. Several new forms were closer in continuity, while
some letters remained ambiguous. This is a small, unblinded inspection, not a measured
accuracy or similarity score. The sample selection may favor the reference forms.

Two equation examples and a graph were rendered at several fixed seeds. The graph uses
handwritten labels, open arrowheads and pen strokes. The optional scan-derived line profiles
supply bounded variations in position and apparent width. The coordinate anchors and
intersection are computed before rendering. Static scans cannot reveal actual pen pressure.

Further evaluation should compare unseen words and graphs at normal reading size with the
writer's feedback. Collect labeled samples of difficult pairs and graph labels if needed.

## Joint selection review

Eight reference word crops were compared with the previous and joint selectors using the same
bank and seed. The target whole-word entries were removed during rendering. Derived fragments
may still share source material with the references. The visual comparison remains private.

Across 20 seeds and eight local words, the previous selector produced 599 accepted bridges,
27 gaps too wide and 3 gaps too high. The joint selector with a higher connection rate produced 611 accepted bridges,
17 gaps too wide and 2 gaps too high. These counts describe attempted joins after bounded
placement adjustments. They do not measure writer recognition or readability.

Graph traces now use the measured profile over the entire line, with exact anchors at the
origin and intersection. The supplied scans did not include a comparable coordinate graph,
so graph likeness has not been validated against a personal reference.

## Joint spacing and ink density

The renderer now adjusts neighboring forms jointly within bounded shifts. In a local comparison
of eight words over 20 seeds, mean absolute vertical join gap decreased from 0.060 to 0.046
of the writing size. Accepted bridges increased from 611 to 624. Wide gaps stayed at 17.
The comparison is unblinded and shares the earlier holdout limitations. It does not establish
a reader accuracy score.

Graph ticks now follow the drawn axis trace. Long lines use a lighter edge and a narrow ink
core. New profiles record normalized darkness alongside width and displacement. The original
pages and the separate worksheet contain no comparable coordinate graph. Graph similarity to
the writer remains unverified.

## Stroke weight experiments

A Windows Russian OCR check on isolated source and generated words performed poorly even on
source scans, so it was unsuitable for measuring readability. A small blinded visual
transcription by the assistant also produced many errors. On a later 12-word comparison,
the unthinned and adaptively thinned profiles each yielded 3 exact transcriptions out of 12.
The source crops yielded 5 out of 12. This is a subjective, single-reader proxy, with ambiguous
source labels and possible sample overlap. It does not establish a readability improvement.

The adaptive profile reduces broad strokes using a bounded modification of Zhang–Suen thinning
[C-013], then smooths the contour. Some thin or disconnected marks can still be lost.
The original profile remains available. Eight same-size visual comparisons and two complete
pages were reviewed. Some generated joins and the graph still differ from the source style.

## Phrase crops and detailed stroke profiles

Adjacent two- and three-word crops now retain observed spacing and shape. A comparison sheet
places source crops beside separate-word and phrase rendering at matched display size.
It uses training samples, so it cannot establish generalization to unseen writing.
Some source crops are blurred and some traced letters remain fragmented. Review new text
and the graph at normal page size before use.

For five usable source lines, comparison against a 129-sample reconstruction of the same
images reduced mean normalized offset error from 0.162 to 0.026 and width error from 0.099
to 0.024 when increasing from 17 to 65 samples. This measures reconstruction against the
same scan. It does not measure writer recognition or legibility.

## Synthetic dataset and page images

A local run generated 968 variations from observed forms, 1,089 connected pairs from 33
available lowercase letters, and 78 document-specific phrase variants. The generated pair
bank fills gaps in the observed bank. The phrase bank uses two- and three-word groups from
the document and retains their vector geometry.

Two renders with the same seed had identical page pixels. Changing the seed changed the
page pixels. A solution and its coordinate graph were inspected at page size. Some forms
remain uneven in weight, and the graph has no comparable writer-specific reference.
These checks establish reproducibility and rendering behavior. They do not measure
human recognition of the writer or prove legibility.

## Open references and connection review

Three OFL fonts were compared with local Cyrillic samples using normalized boundary
distance. Marck Script, Bad Script and Caveat each differ visibly from the writer.
The best per-letter distances at a 3.5-pixel threshold selected 28 of 66 cases.
The supplemental bank retains licenses and source hashes. The comparison uses the same
samples for selection and scoring. It provides no independent evidence of writer likeness.

An approximate ink-projection test used 705 boundary windows from 11 images in three
filename groups. Leave-image-out Brier scores were 0.17060 for the global rate and
0.16522 for a hierarchical estimate with strength 20. Leave-group-out scores were
0.25459 and 0.25323 respectively. Filename groups do not identify writers.
The proxy cannot distinguish pen lifts from segmentation errors. The new renderer
uses conservative geometry and allows separate letters. A full two-page example was
inspected at page size. Some forms remain uneven and the graph is unverified against
a comparable personal graph. Private examples and banks remain outside Git.
