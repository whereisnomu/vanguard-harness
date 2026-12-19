"""Geometry features for already-binarized handwriting crops.

These measurements describe visible ink. They cannot recover pen pressure,
stroke order, authorship, or a writer's emotional state from a scan.
"""

from collections import defaultdict
from math import isfinite
from statistics import median


def measure_mask(rows, *, baseline, x_height):
    """Measure a bounded rectangular 0/1 mask in pixel coordinates."""
    if not isinstance(rows, (tuple, list)) or not 1 <= len(rows) <= 512:
        raise ValueError("Expected 1..512 mask rows")
    if not isinstance(rows[0], (tuple, list, bytes, bytearray)) or not 1 <= len(rows[0]) <= 512:
        raise ValueError("Expected 1..512 mask columns")
    width, height = len(rows[0]), len(rows)
    if (
        type(baseline) not in (int, float)
        or type(x_height) not in (int, float)
        or not isfinite(baseline)
        or not isfinite(x_height)
        or not 0 <= baseline <= height
        or not 0 < x_height <= height
    ):
        raise ValueError("Invalid baseline or x-height in pixels")
    ink = set()
    for y, row in enumerate(rows):
        if not isinstance(row, (tuple, list, bytes, bytearray)) or len(row) != width:
            raise ValueError("Mask must be rectangular")
        for x, value in enumerate(row):
            if type(value) not in (int, bool) or value not in (0, 1):
                raise ValueError("Mask values must be 0 or 1")
            if value:
                ink.add((x, y))
    if not ink:
        return {"ink_pixels": 0, "flags": ["empty"], "bbox_px": None}
    xs, ys = zip(*ink)
    left, top, right, bottom = min(xs), min(ys), max(xs) + 1, max(ys) + 1
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    variance_y = sum((y - my) ** 2 for y in ys)
    # Positive slant means the upper part leans right in image coordinates.
    slant = -sum((x - mx) * (y - my) for x, y in ink) / variance_y if variance_y else None
    remaining, components = set(ink), 0
    while remaining:
        components += 1
        queue = [remaining.pop()]
        while queue:
            x, y = queue.pop()
            for neighbor in (
                (x - 1, y),
                (x + 1, y),
                (x, y - 1),
                (x, y + 1),
                (x - 1, y - 1),
                (x + 1, y - 1),
                (x - 1, y + 1),
                (x + 1, y + 1),
            ):
                if neighbor in remaining:
                    remaining.remove(neighbor)
                    queue.append(neighbor)
    columns = set(xs)
    gaps = sum(x not in columns and x - 1 in columns for x in range(left + 1, right))
    flags = []
    if left == 0 or top == 0 or right == width or bottom == height:
        flags.append("touches_crop_edge")
    if (bottom - top) / x_height < 0.25:
        flags.append("very_small_ink")
    return {
        "ink_pixels": len(ink),
        "bbox_px": [left, top, right, bottom],
        "width_xheight": (right - left) / x_height,
        "height_xheight": (bottom - top) / x_height,
        "descent_xheight": max(0, bottom - baseline) / x_height,
        "slant_dx_per_up_px": slant,
        "ink_fraction_in_bbox": len(ink) / ((right - left) * (bottom - top)),
        "components_8_connected": components,
        "internal_column_gaps": gaps,
        "flags": flags,
    }


def summarize_features(samples):
    """Summarize measured features by explicitly supplied label and count."""
    groups = defaultdict(list)
    for label, features in samples:
        if not isinstance(label, str) or not label or not isinstance(features, dict):
            raise ValueError("Expected label/feature pairs")
        groups[label].append(features)
    keys = (
        "width_xheight",
        "height_xheight",
        "descent_xheight",
        "slant_dx_per_up_px",
        "ink_fraction_in_bbox",
        "components_8_connected",
        "internal_column_gaps",
    )
    result = {}
    for label, rows in sorted(groups.items()):
        metrics = {}
        for key in keys:
            values = [row[key] for row in rows if isinstance(row.get(key), (int, float))]
            if values:
                center = median(values)
                metrics[key] = {
                    "n": len(values),
                    "median": center,
                    "mad": median(abs(v - center) for v in values),
                }
        result[label] = {
            "sample_count": len(rows),
            "metrics": metrics,
            "flagged_count": sum(bool(row.get("flags")) for row in rows),
        }
    return result
