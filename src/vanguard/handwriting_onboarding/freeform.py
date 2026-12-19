"""Conservative transcript-assisted line and word segmentation.

This never splits cursive into characters. Ambiguous spacing is rejected.
"""

import math

from .features import measure_mask
from .layout import _digest
from .review import valid_label
from .scan import normalized


def _cuts(active, count, minimum):
    if count < 1 or not active:
        raise ValueError("No ink or empty transcript")
    gaps = [(b - a - 1, (a + b) // 2) for a, b in zip(active, active[1:]) if b > a + 1]
    if count == 1:
        return []
    gaps.sort(reverse=True)
    if len(gaps) < count - 1 or gaps[count - 2][0] < minimum:
        raise ValueError("Insufficient separation for the transcript")
    if len(gaps) >= count and gaps[count - 2][0] < 1.25 * gaps[count - 1][0]:
        raise ValueError("Ambiguous spacing; use a worksheet or a clearer scan")
    return sorted(cut for _, cut in gaps[: count - 1])


def segment_freeform(gray, lines):
    """Return word crops from a selected scan and transcript.

    Coordinates refer to the resized image. Every candidate needs review.
    """
    from PIL import Image, ImageOps

    if (
        not isinstance(lines, list)
        or not 1 <= len(lines) <= 30
        or any(not isinstance(s, str) or not s.strip() or len(s) > 200 for s in lines)
    ):
        raise ValueError("Transcript must contain 1..30 nonempty lines")
    words = [line.split() for line in lines]
    if sum(map(len, words)) > 99 or any(not valid_label(w) for line in words for w in line):
        raise ValueError("Use up to 99 words of 1..16 supported characters")
    image = gray.copy()
    image.thumbnail((1800, 2400), Image.Resampling.LANCZOS)
    image = normalized(image)
    mask = image.point(lambda v: 1 if v < 135 else 0)
    width, height = mask.size
    raw = mask.tobytes()
    active = [y for y in range(height) if sum(raw[y * width : (y + 1) * width]) >= 2]
    cuts = _cuts(active, len(lines), max(4, height // (len(lines) * 12)))
    edges = [0, *cuts, height]
    result = []
    for i, labels in enumerate(words):
        y0, y1 = edges[i : i + 2]
        bbox = mask.crop((0, y0, width, y1)).getbbox()
        if not bbox:
            raise ValueError("A transcript line has no ink")
        left, t, r, b = bbox
        t, b = t + y0, b + y0
        line_height = b - t
        if line_height < 5:
            raise ValueError("Ink lines are too small")
        cols = mask.crop((left, t, r, b)).transpose(Image.Transpose.TRANSPOSE).tobytes()
        active_x = [x for x in range(r - left) if any(cols[x * line_height : (x + 1) * line_height])]
        xcuts = _cuts(active_x, len(labels), max(3, round(line_height * 0.22)))
        xedges = [left, *(left + x for x in xcuts), r]
        for j, label in enumerate(labels):
            a, z = xedges[j : j + 2]
            local = mask.crop((a, t, z, b)).getbbox()
            if not local:
                raise ValueError("A transcript word has no ink")
            x, yy, xx, bb = local
            x, xx, yy, bb = x + a, xx + a, yy + t, bb + t
            pad = max(3, round(line_height * 0.18))
            box = (max(0, x - pad), max(0, yy - pad), min(width, xx + pad), min(height, bb + pad))
            crop = image.crop(box)
            original = crop.size
            crop.thumbnail((400, 400), Image.Resampling.LANCZOS)
            crop = ImageOps.expand(crop, border=4, fill=255)
            sy = (crop.height - 8) / original[1]
            baseline = min(crop.height, 4 + (b - line_height * 0.12 - box[1]) * sy)
            unit = min(crop.height, max(1, line_height * 0.65 * sy))
            pixels = crop.point(lambda v: 1 if v < 150 else 0).tobytes()
            rows = [pixels[k : k + crop.width] for k in range(0, len(pixels), crop.width)]
            features = measure_mask(rows, baseline=baseline, x_height=unit)
            flags = [*features["flags"], "estimated_geometry", "transcript_alignment"]
            result.append(
                {
                    "id": f"p001-c{len(result) + 1:02d}",
                    "text": label,
                    "page": 1,
                    "box": list(box),
                    "crop_size": list(crop.size),
                    "baseline": baseline,
                    "x_height": unit,
                    "features": features,
                    "flags": flags,
                    "image": crop,
                }
            )
    return result


def freeform_layout(candidates, source_size, *, alignment="transcript"):
    cells = [
        {k: c[k] for k in ("id", "text", "box", "crop_size", "baseline", "x_height")} for c in candidates
    ]
    layout = {
        "version": 1,
        "set": "freeform",
        "source_size": list(source_size),
        "alignment": alignment,
        "pages": [{"number": 1, "cells": cells}],
    }
    return {**layout, "sha256": _digest(layout)}


def validate_freeform(layout):
    if not isinstance(layout, dict) or set(layout) != {
        "version",
        "set",
        "source_size",
        "alignment",
        "pages",
        "sha256",
    }:
        raise ValueError("Invalid freeform map")
    if (
        layout["version"] != 1
        or layout["set"] != "freeform"
        or layout["sha256"] != _digest({k: v for k, v in layout.items() if k != "sha256"})
    ):
        raise ValueError("Invalid freeform map fingerprint")
    if layout["alignment"] not in ("transcript", "manual"):
        raise ValueError("Invalid freeform alignment")
    size = layout["source_size"]
    if (
        not isinstance(size, list)
        or len(size) != 2
        or any(type(v) is not int or not 1 <= v <= 2400 for v in size)
    ):
        raise ValueError("Invalid freeform source dimensions")
    pages = layout["pages"]
    if (
        not isinstance(pages, list)
        or len(pages) != 1
        or not isinstance(pages[0], dict)
        or pages[0].get("number") != 1
    ):
        raise ValueError("Invalid freeform page")
    cells = pages[0].get("cells")
    if not isinstance(cells, list) or not 1 <= len(cells) <= 99:
        raise ValueError("Invalid freeform cells")
    for i, cell in enumerate(cells, 1):
        if (
            not isinstance(cell, dict)
            or set(cell) != {"id", "text", "box", "crop_size", "baseline", "x_height"}
            or cell["id"] != f"p001-c{i:02d}"
            or not valid_label(cell["text"])
        ):
            raise ValueError("Invalid freeform cell")
        box, crop = cell["box"], cell["crop_size"]
        if (
            not isinstance(box, list)
            or len(box) != 4
            or any(type(v) is not int for v in box)
            or not (0 <= box[0] < box[2] <= size[0] and 0 <= box[1] < box[3] <= size[1])
            or not isinstance(crop, list)
            or len(crop) != 2
            or any(type(v) is not int or not 1 <= v <= 408 for v in crop)
        ):
            raise ValueError("Invalid freeform crop geometry")
        for value in (cell["baseline"], cell["x_height"]):
            if type(value) not in (int, float) or not math.isfinite(value) or not 0 < value <= crop[1]:
                raise ValueError("Invalid freeform baseline or x-height")
    return layout


def segment_unlabeled(gray):
    """Propose word crops without OCR. Labels must be entered during review.

    Spacing is a heuristic. Connected lines or unclear word boundaries should be
    reviewed or processed with a supplied transcript instead.
    """
    from PIL import Image

    image = gray.copy()
    image.thumbnail((1800, 2400), Image.Resampling.LANCZOS)
    image = normalized(image)
    mask = image.point(lambda v: 1 if v < 135 else 0)
    width, height = mask.size
    raw = mask.tobytes()
    active = [y for y in range(height) if sum(raw[y * width : (y + 1) * width]) >= 2]
    if not active:
        raise ValueError("No ink found")
    gap = max(4, round(min(width / 100, height / 150)))
    bands = []
    start = end = active[0]
    for y in active[1:]:
        if y - end > gap:
            bands.append((start, end + 1))
            start = y
        end = y
    bands.append((start, end + 1))
    if len(bands) > 30:
        raise ValueError("Too many proposed lines; supply a transcript or a smaller image")
    lines = []
    for top, bottom in bands:
        region = mask.crop((0, top, width, bottom)).transpose(Image.Transpose.TRANSPOSE).tobytes()
        h = bottom - top
        xs = [x for x in range(width) if any(region[x * h : (x + 1) * h])]
        if not xs:
            continue
        word_gap = max(4, round(h * 0.35))
        count = 1 + sum(b - a - 1 >= word_gap for a, b in zip(xs, xs[1:]))
        lines.append(" ".join(["?"] * count))
    candidates = segment_freeform(gray, lines)
    for candidate in candidates:
        candidate["flags"].remove("transcript_alignment")
        candidate["flags"].append("unlabeled")
    return candidates
