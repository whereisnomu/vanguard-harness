# Local document generation

Vanguard can turn structured text and LaTeX mathematics into Markdown, LaTeX, PDF and Word
documents. Start with `examples/document-generation/example.json`.

```powershell
vanguard document render examples/document-generation/example.json --output my-work --format md tex
vanguard document render examples/document-generation/example.json --output my-pdf --format pdf tex --fetch
vanguard document render examples/document-generation/example.json --output my-word --format docx
```

Output paths are the supplied stem plus each extension. Existing files are never replaced.
Use a new stem for each revision. The output directory must already exist.

## Input

The UTF-8 JSON object has a `title` and a list of `blocks`. Each block contains exactly one field
named `heading`, `text`, `math`, `paragraph` or `page_break`. A paragraph is a list of parts containing
`text` or `math` and supports formulas within a sentence. Math contains LaTeX without dollar
delimiters. Use standard commands such as `\frac`, `\sqrt`, `\sum`, `\left` and
`\right`. Matrices and cases are supported. The renderer restricts commands and environments
to the sets in `src/vanguard/documents.py`. Arbitrary TeX programs are not supported.

Use `{"page_break": true}` as a block to start the next page. A leading break creates
a title page. Trailing and consecutive breaks are rejected. LaTeX honors the break directly. Markdown includes a print-oriented HTML marker
whose behavior depends on the viewer. DOCX conversion supplies a Pandoc OpenXML
page break.

## Dependencies

Markdown and LaTeX need only Python. PDF requires Tectonic on PATH and a Unicode TrueType font.
On Windows the renderer uses Times New Roman by default. Supply another font with
`--font C:\path\to\font.ttf`. On other platforms it looks for DejaVu Serif or Times New Roman.
Tectonic uses its cached packages by default. The first compilation may need `--fetch` to
download missing TeX packages. DOCX requires Pandoc on PATH. These tools run locally. Pandoc
converts equations to Word math where supported.

The exported TeX source looks for a file named `body.ttf` beside it and otherwise uses
Times New Roman. To reproduce a PDF made with a custom font, place that font beside the
source under the name `body.ttf` before compiling with a Unicode TeX engine.
