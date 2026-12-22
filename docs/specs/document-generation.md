# Local document generation

## Goal

- Objective: Generate editable documents and PDF from structured text and LaTeX mathematics locally.
- Status: implemented
- Source: user-request
- Next action: Review a larger private glyph bank and the resulting page layout with the user.

## Success criteria

1. A JSON document can contain text, headings and inline or display mathematics.
2. Markdown and LaTeX can be generated without external tools.
3. PDF can be produced with Tectonic and an optional supplied font. DOCX can be produced with Pandoc.
4. Existing outputs are preserved and external tools run without a shell.
5. Instructions explain font preparation, dependencies and limits.
6. Cropped handwriting images can be traced into an SVG bank, and varied glyphs and groups
   can be placed in SVG and PDF pages with vector mathematics.

## Design and handoff

Use a bounded JSON input format and generate all requested files in a temporary directory before
copying them to new output paths. Restrict math commands to a documented set. Use Tectonic's
untrusted mode and cached resources by default. Allow resource downloads only with an explicit flag.
The SVG workflow traces cropped images of glyphs and groups. Full pages require cropping first.
A font made from the user's own writing can also be supplied for body text. Mathematics remains
typeset. No personal samples are stored in the repository. Review the rendered pages before
sharing a document.

The existing worktree contains unrelated changes, so Vanguard's planner cannot start a managed run
there. The implementation uses new files and narrowly scoped edits without modifying those changes.
