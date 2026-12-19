"""Load explicitly synthetic image-generated handwriting specimens."""

import gzip
import statistics
import xml.etree.ElementTree as ET
from pathlib import Path

from .handwriting import MAX_SVGZ_EXPANDED_BYTES, load_glyphs


def _fit_group(form, expected):
    """Match a connected crop to the scale of the surrounding personal glyphs."""
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.svgLib.path import parse_path

    paths, advance, baseline = form
    sx = max(.85, min(1.8, .86 * expected / advance))
    sy = max(.95, min(1.35, sx**.65))
    fitted = []
    for path in paths:
        pen = SVGPathPen(None)
        parse_path(path, TransformPen(pen, (sx, 0, 0, sy, 0, baseline*(1-sy))))
        fitted.append(pen.getCommands())
    return fitted, advance*sx, baseline


def add_specimens(bank, paths):
    """Append synthetic specimens, keeping their indices separate from observed forms."""
    starts = {}
    widths = {key: statistics.median(form[1] for form in forms)
              for key, forms in bank.items() if len(key) == 1 and forms}
    for path in paths:
        path = Path(path)
        # load_glyphs enforces size, shape and path restrictions before provenance is read.
        specimens = load_glyphs(path)
        if path.suffix.lower() == ".svgz":
            with gzip.open(path, "rb") as stream:
                raw = stream.read(MAX_SVGZ_EXPANDED_BYTES + 1)
        else:
            raw = path.read_bytes()
        if ET.fromstring(raw).get("data-origin") != "imagegen-synthetic":
            raise ValueError("specimen bank requires imagegen-synthetic provenance")
        for key, options in specimens.items():
            starts.setdefault(key, len(bank.get(key, [])))
            if len(key) > 1 and all(c in widths for c in key):
                expected = sum(widths[c] for c in key)
                options = [_fit_group(form, expected) for form in options]
            bank.setdefault(key, []).extend(options)
    return starts
