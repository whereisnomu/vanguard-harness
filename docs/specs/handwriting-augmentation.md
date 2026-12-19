# Synthetic handwriting variants

## Goal

Generate a reusable local dataset of variations of observed letters, connected groups and
short phrases. Generate missing Cyrillic pairs and document-specific phrases from the
available writing. Use the banks together with the original style when rendering a
solution as vector handwriting, PDF or PNG. Preserve the source text and math.

## Workflow

1. Extract an observed style from annotated private scans using `document ink-style`.
2. Run `document ink-augment` on the style and any additional character banks. Choose a seed
   and one to four variants per observed form.
3. Pass the resulting `.svgz` to `document handwriting` with `--extra-glyphs` and the
   original profile with `--style`. The renderer selects among observed and synthetic forms.
4. Review the rendered pages for spelling, readable joins and accurate plots.

The generated bank contains actual vector outlines and records a source digest and seed.
The source bank remains unchanged. Variations use smooth, bounded geometric deformation.
They do not represent newly observed writing or a reconstruction of pen motion. They do
not invent missing letters or words. Phrase variants require an observed phrase.

## Acceptance

- The same inputs and seed produce identical compressed bytes.
- Different variants retain text labels and valid SVG geometry.
- Observed and synthetic forms can be used together by the renderer.
- Compressed and expanded banks have size limits.
- Personal source scans, banks and rendered pages stay outside the repository.

## Pairs, phrases and images

`ink-pairs` constructs pairs using the main stroke contacts of available lowercase Cyrillic
letters. It only fills missing pairs during rendering. `ink-phrases` renders new two- and
three-word groups found in a document and stores their vector outlines. It skips groups
already present in the observed bank. Both commands use seeded variation and record
source digests. Compressed banks have separate compressed and expanded size limits.

`document handwriting --format png` rasterizes the same page geometry used for PDF.
The `--dpi` range is 72..300. Photo transcription and solution verification happen before
the JSON rendering step.
