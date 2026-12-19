---
name: handwriting-studio
description: Use Handwriting Studio to extract reviewed handwriting samples from explicitly selected local images, produce SVG glyph banks and PDF previews, or create printable worksheets.
compatibility: Requires Python 3.12+ and the handwriting-studio CLI.
metadata:
  version: "0.1.0"
---

# Handwriting Studio

Use the installed `handwriting-studio` command. If only Vanguard is installed, use
`vanguard document ink-onboard` for batch commands. Run `handwriting-studio --help` to
inspect the available commands. For interactive review, start
`handwriting-studio serve` and give the user the loopback address. The user selects
the image, reviews labels and downloads the exported files.

For a printable worksheet, use `handwriting-studio sheet --output NEW_DIRECTORY`.
Use `extract --help` for selected worksheet photos. Use `freeform --help` for
a free-form image and `export --help` for reviewed decisions. Output directories
must be new and outside Git checkouts.

Keep images, crops and banks local. Ask the user to select files and review
uncertain labels. Do not claim to infer physical pressure or authorship from scans.
Do not upload samples or install packages without user authorization.