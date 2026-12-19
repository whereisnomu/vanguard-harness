"""Convert an already isolated binary ink mask to a renderer glyph form.

This pure transformation does not open files or infer labels. The caller must
review the crop and supply its baseline and x-height in pixels.
"""

import math

from .features import measure_mask
from .review import valid_label


def mask_to_form(mask, *, baseline, x_height, label):
    """Return (SVG path list, advance, baseline) for a reviewed sample."""
    if not valid_label(label):
        raise ValueError("Invalid handwriting label")
    features = measure_mask(mask, baseline=baseline, x_height=x_height)
    if not features["ink_pixels"]:
        raise ValueError("Empty ink mask")
    left, top, right, bottom = features["bbox_px"]
    scale = 31 / x_height
    advance = math.ceil((right - left) * scale + 8)
    if advance > 400 or 75 + (top - baseline) * scale < 0 or 75 + (bottom - baseline) * scale > 100:
        raise ValueError("Ink does not fit the renderer's glyph coordinate system")
    from vanguard.glyphs import _contours

    pixels = {(x - left, y - top) for y in range(top, bottom) for x in range(left, right) if mask[y][x]}
    paths = []
    for contour in _contours(pixels):
        points = [(4 + x * scale, 75 + (y + top - baseline) * scale) for x, y in contour]
        if len(points) < 6:
            path = "M" + " L".join(f"{x:.2f} {y:.2f}" for x, y in points) + " Z"
        else:
            mids = [
                ((p[0] + points[(i + 1) % len(points)][0]) / 2, (p[1] + points[(i + 1) % len(points)][1]) / 2)
                for i, p in enumerate(points)
            ]
            commands = [f"M{mids[-1][0]:.2f} {mids[-1][1]:.2f}"]
            commands.extend(f"Q{x:.2f} {y:.2f} {u:.2f} {v:.2f}" for (x, y), (u, v) in zip(points, mids))
            path = " ".join(commands) + " Z"
        paths.append(path)
    path = " ".join(paths)
    if not path or len(path) > 100000:
        raise ValueError("Empty or excessively complex glyph contour")
    return [path], advance, 75


def reviewed_bank(accepted):
    """Build the in-memory bank from explicitly accepted records only."""
    if not isinstance(accepted, list):
        raise ValueError("Expected accepted candidate records")
    bank = {}
    for sample in accepted:
        if not isinstance(sample, dict) or not all(
            k in sample for k in ("text", "mask", "baseline", "x_height")
        ):
            raise ValueError("Incomplete accepted sample")
        form = mask_to_form(
            sample["mask"], baseline=sample["baseline"], x_height=sample["x_height"], label=sample["text"]
        )
        bank.setdefault(sample["text"], []).append(form)
    return bank
