"""Exploratory offline slant estimates from horizontal ink bands.

Projection scores are sensitive to page rotation, letter shapes and diagrams.
They describe the image only and cannot establish handedness or pen pressure.
"""

import math

from .ink_scan import _image_array


def estimate_slant(image):
    import numpy as np

    rgb = _image_array(image).astype(np.float32)
    gray = .299*rgb[:, :, 0] + .587*rgb[:, :, 1] + .114*rgb[:, :, 2]
    threshold = max(80, min(200, int(np.percentile(gray, 95))-55))
    mask = gray < threshold
    height, width = mask.shape
    rows = np.flatnonzero(mask.sum(axis=1) >= max(1, round(width*.001)))
    bands = np.split(rows, np.flatnonzero(np.diff(rows) > max(2, height//700))+1) if len(rows) else []
    estimates = []
    for band in bands[:200]:
        top, bottom = int(band[0]), int(band[-1])+1
        ys, xs = np.nonzero(mask[top:bottom])
        if bottom-top < 5 or len(xs) < 40:
            continue
        # Bound work on high-resolution scans with deterministic subsampling.
        if len(xs) > 12000:
            indices = np.linspace(0, len(xs)-1, 12000, dtype=int)
            xs, ys = xs[indices], ys[indices]
        scores = []
        pad = math.ceil((bottom-top)*math.tan(math.radians(18))) + 2
        for angle in range(-18, 19, 2):
            corrected = np.rint(xs + (ys-(bottom-top-1))*math.tan(math.radians(angle))).astype(int) + pad
            profile = np.bincount(corrected, minlength=width+2*pad)
            scores.append((int(profile @ profile), angle))
        score, angle = max(scores, key=lambda item: (item[0], -abs(item[1])))
        distant = max(s for s, a in scores if abs(a-angle) >= 6)
        estimates.append({"top_px": top, "bottom_px": bottom, "slant_deg": angle,
                          "relative_score_gap": round((score-distant)/max(score, 1), 4),
                          "at_search_limit": abs(angle) == 18})
    angles = [item["slant_deg"] for item in estimates]
    return {"method": "projection profile, exploratory", "positive_direction": "top right",
            "threshold": threshold, "bands": estimates,
            "median_slant_deg": float(np.median(angles)) if angles else None,
            "limitations": "Page rotation, diagrams and letter shapes affect estimates. "
                           "The score gap is not a calibrated confidence."}
