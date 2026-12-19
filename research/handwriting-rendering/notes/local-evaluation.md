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

## Context fragments and Carnot diagram

An experiment extracted more short groups using partially aligned word boundaries. On 18 words
with one seed, mean normalized contour distance was 1.7510 for the baseline and 1.7561 for
the candidate. Lower is closer. Exact target words and matching phrases were excluded.
Candidate fragments from the target word were also excluded. Baseline fragment provenance
was unavailable and source scans could overlap training. The difference is small and the
sample is not independent. Visual inspection found broken and misplaced strokes in some
candidate groups. The experiment was rejected and the baseline retained.

Global and sampled slant adjustments also increased contour distance and slant error in a
separate 18-word, three-seed comparison. No slant adjustment was adopted.

The Carnot diagram uses normalized p–V coordinates, two isotherms and two adiabats. Tests
check closure and the pV and pV^γ invariants. A local render was inspected for label placement.
No comparable handwritten personal Carnot diagram was available for measuring similarity.
Private comparison images and source scans remain outside the repository.

## Letter variants, spacing and line variation

A local bank contains 660 generated forms for 66 Cyrillic letters. Each letter has up to ten
styles. Some forms use licensed cursive or print references, with provenance recorded in the
private bank. They remain synthetic. There are no ten new observed samples per letter.

A width experiment sampled 48 words from eight images and used two seeds. The width model
excluded each target image and all selected target words. The underlying glyph bank could
still include material from those images. Mean absolute width error in source x-height units
was 1.669 before correction and 1.195 with the selected bounded correction. Mean contour
distance changed from 1.890 to 1.853. These are geometric measurements, not readability scores.

A separate visual comparison used nine target words and three seeds. In the prototype, the
baseline produced 100 bridges across 127 join calls. The candidate produced 127 bridges across
151 calls, including fallback calls. Mean bridge length was 1.921 and 1.793 points respectively.
A later change added an ink-intersection check to fallback joins. The check samples a straight
line between contacts and can miss the actual curved path. Some letters still appear separate
in the comparison. Contact points come from filled outlines and cannot reveal the real pen
trajectory. The comparison used an earlier profile for the baseline, so it does not isolate the
effect of the fallback.

A three-page Carnot example was inspected at page size. Larger labels and text were visible,
although some words remained uneven. The private page renders and comparison sheets are kept
outside Git. Independent transcription and review of likeness are still needed.

Line variation is a bounded simulation. Its amplitude is a user setting and was not measured
from the author's fatigue. No private scan or solution was sent to an external service.

## Synthetic benchmark review

The separate synthetic benchmark in synthetic-benchmark/ uses a procedural alphabet and
held-out words. It does not use personal scans. Across eight words and five seeds, the
candidate and baseline contour distances were 1.2758 and 1.2793. The letter classifier
scored 75/110 for both. The candidate guard accepted 25 of 105 attempted bridges versus 60
for the baseline. Its sampled intersection check flagged zero versus ten collisions.
These diagnostics use the same geometric guard as the candidate and cannot establish
human legibility. The generated alphabet is primarily print-like. Forward contacts and the
guard remain optional pending review on real cursive. The benchmark predates the latest
fallback contact changes and should be rerun when comparing those changes.

## Final page and source comparison

A private comparison sheet places 11 cropped source words beside two current renders.
All matching whole-word and phrase keys were removed from the render bank for this sheet.
Individual glyphs may still come from the same scans. Some generated joins and letter shapes
remain visibly different from the source. This sheet is for review and is not a blinded test.

The final Carnot PDF was inspected at page size. Diagram labels use short pen trajectories
for clearer digits and axes. The fourth state label is placed below the curve. Curves retain
their exact state endpoints and use a bounded, smooth deviation between them. The updated
synthetic benchmark was rerun locally and returned the same aggregate scores as above.

## Unblinded limitations and a rejected clarity experiment

A local visual transcription trial shuffled the order of baseline and current renders for
14 words. The assistant transcribed the sheet before reading the key. Both versions scored
11/14. A second 14-word trial compared current selection with a prototype penalizing shapes
closer to a different letter in licensed print references. Both scored 13/14. The prototype
was rejected. Each pair showed the same word twice, so the transcriptions could influence
each other. These are small assistant-read trials without an independent human reader.
They provide no evidence that the new renderer improved overall human legibility.
The sheets, keys and transcriptions remain private.

## Curved cuts for connected fragments

A local prototype found curved cuts through annotated word images with fewer ink pixels on
the cut than vertical cuts in 12 examples, 48 versus 220. This measures cut placement only.
In a separate 10-word source-file holdout, just five new fragment keys were available and the
mean contour distance remained 2.049 for both versions. Existing glyph banks could overlap
the source file. The prototype was rejected and no seam extraction was enabled.

## Expanded variation bank

The latest bank adds broader but bounded changes in letter proportions and slant. Angular,
quick and rounded variants also adjust curve handles while preserving their endpoints.
The 66-letter bank contains 660 forms with no skipped variants. Some use licensed reference
forms and some reuse observed outlines with transformations.

A third shuffled visual trial used 14 new words. Both the baseline and the latest candidate
were transcribed correctly for 13/14 words by the assistant. The paired layout and small
sample limit this result. The trial does not establish a readability improvement.

## Manual connection crop

A local trial cropped ля from the annotated word для and compared it with generated contacts
on six words across three seeds. The crop was visually compressed and may cut the entry
stroke. It was rejected. The renderer continues to form the pair from individual letters. The private crop and comparison
were not added to the repository.

## Target-word connectivity against the committed baseline

The committed HEAD renderer and current renderer each generated 20 seeds per target at
24 points and 144 dpi. After thresholding at 160, eight-connected ink components smaller
than five pixels were ignored. The mean component count changed from 1.60 to 1.00 for ля,
3.70 to 1.85 for джоулях and 4.90 to 3.75 for постоянную. Для remained at 1.00.
The largest-component fraction for джоулях changed from 0.459 to 0.784.

This measures connected ink, including accidental contacts. It does not measure legibility
or writing order. Natural handwriting may contain pen lifts. The comparison includes all
renderer changes, so it cannot isolate the effect of one change.
