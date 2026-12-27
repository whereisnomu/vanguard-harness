---
name: vanguard-document
description: Create local Markdown, LaTeX, PDF or Word documents from structured JSON using Vanguard document rendering when the user requests a document file.
---

# Vanguard document rendering

Resolve the project root and prepare a UTF-8 JSON document with a title and
blocks as described by `vanguard document render --help` and the installed
document generation guide. Use `vanguard_document_render` with explicit
project-relative input and output paths and requested formats.

The tool creates new files only and does not fetch packages. PDF needs a local
font and Tectonic, and Word needs Pandoc. Report missing dependencies without
installing them. Use the existing handwriting workflow when handwriting is
requested and that skill is available. Review rendered files before reporting
completion.
