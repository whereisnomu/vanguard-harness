"""Describe visible geometry and repetition in a local SVG handwriting bank."""

import gzip
import xml.etree.ElementTree as ET
from pathlib import Path
from statistics import median

from .handwriting import MAX_SVGZ_EXPANDED_BYTES, load_glyphs
from .ink_proportions import _bounds


def bank_report(source):
    """Measure supplied outlines. These are geometric descriptors, not writer traits."""
    source = Path(source)
    bank = load_glyphs(source)
    if source.suffix.lower() == ".svgz":
        with gzip.open(source, "rb") as stream:
            raw = stream.read(MAX_SVGZ_EXPANDED_BYTES + 1)
    else:
        raw = source.read_bytes()
    root = ET.fromstring(raw)

    def summary(values):
        center = median(values)
        return {"median": round(center, 4), "mad": round(median(abs(v-center) for v in values), 4)}

    keys = {}
    for key, forms in sorted(bank.items()):
        widths, heights, descents = [], [], []
        for paths, _, baseline in forms:
            boxes = [box for path in paths if (box := _bounds(path))]
            if not boxes:
                continue
            widths.append(max(b[2] for b in boxes)-min(b[0] for b in boxes))
            bottom = max(b[3] for b in boxes)
            heights.append(bottom-min(b[1] for b in boxes))
            descents.append(max(0, bottom-baseline))
        entry = {"forms": len(forms), "distinct_path_sets": len({tuple(f[0]) for f in forms})}
        if widths:
            entry.update(width=summary(widths), height=summary(heights), descent=summary(descents))
        keys[key] = entry
    return {"origin": root.get("data-origin", "unspecified"), "units": "svg user units",
            "key_count": len(keys), "keys": keys,
            "limits": "Path-set equality detects exact repeats only. Geometry cannot measure emotion or pressure."}
