"""Bounded, image-based fitting of rendered handwriting to authored targets.

These measurements describe raster geometry. They do not measure a writer's
physical pressure, attention, or emotional state.
"""

import math
from statistics import median


def measure_fit(rasters, words, dpi, size, slant, stroke_width, mood=None, direction=None, style=None):
    import numpy as np

    from .ink_atlas import _slant
    from .ink_connections import ConnectionModel, boundary_observations
    from .ink_generated_audit import _refine_phrases, measure_legibility
    from .ink_slant import estimate_slant

    scale = dpi / 72
    connections = ConnectionModel(style)
    groups = {}
    for word in words:
        if word.get("role") != "formula" and any(c.isalpha() for c in word["text"]):
            groups.setdefault(word["page"], []).append(dict(word))
    lines = []
    for page, entries in sorted(groups.items()):
        raster = rasters[page].convert("L")
        _refine_phrases(raster, entries, scale)
        by_line = {}
        for entry in entries:
            by_line.setdefault(entry["baseline"], []).append(entry)
        for baseline, line in sorted(by_line.items()):
            boxes, boxed_entries = [], []
            for entry in line:
                a, b, c, d = entry["bbox"]
                box = (max(0, math.floor(a*scale)), max(0, math.floor(b*scale)),
                       min(raster.width, math.ceil(c*scale)), min(raster.height, math.ceil(d*scale)))
                if box[2] > box[0] and box[3] > box[1]:
                    boxes.append(box)
                    boxed_entries.append(entry)
            if not boxes:
                continue
            left, top = min(b[0] for b in boxes), min(b[1] for b in boxes)
            right, bottom = max(b[2] for b in boxes), max(b[3] for b in boxes)
            mask = np.asarray(raster.crop((left, top, right, bottom))) < 150
            if mask.sum() < 40:
                continue
            padded = np.pad(mask, 1)
            interior = (mask & padded[:-2, 1:-1] & padded[2:, 1:-1]
                        & padded[1:-1, :-2] & padded[1:-1, 2:])
            edge = 1-float(interior.sum())/float(mask.sum())
            heights, gaps, observed_joins, expected_joins = [], [], [], []
            for entry, (a, b, c, d) in zip(boxed_entries, boxes, strict=True):
                ink = np.asarray(raster.crop((a, b, c, d))) < 150
                ys, _ = np.nonzero(ink)
                if len(ys) < 8:
                    continue
                heights.append(float(np.percentile(ys, 95)-np.percentile(ys, 5)+1))
                occupied = ink.any(axis=0)
                xs = np.flatnonzero(occupied)
                gaps.append(float((~occupied[xs[0]:xs[-1]+1]).mean()))
                text = entry["text"].lower()
                observations = boundary_observations(text, occupied[xs[0]:xs[-1]+1].tolist())
                for pair, joined in observations:
                    if all("а" <= char <= "я" or char == "ё" for char in pair):
                        observed_joins.append(float(joined))
                        expected_joins.append(connections.probability(pair))
            center = median(heights) if heights else 1
            dispersion = median(abs(h-center) for h in heights)/center if heights else 0
            bottoms = []
            for chunk in np.array_split(mask, min(12, mask.shape[1]), axis=1):
                ys, _ = np.nonzero(chunk)
                if len(ys) >= 5:
                    bottoms.append(float(np.percentile(ys, 90)))
            baseline_drift = 0
            if len(bottoms) >= 3:
                x = np.arange(len(bottoms))
                trend = np.polyval(np.polyfit(x, bottoms, 1), x)
                baseline_drift = float(np.sqrt(np.mean((bottoms-trend)**2)))/max(center, 1)
            slant_estimate = estimate_slant(raster.crop((left, top, right, bottom)).convert("RGB"))
            measured_slant = slant_estimate["median_slant_deg"]
            lines.append(dict(page=page, baseline=baseline,
                              slant=measured_slant if measured_slant is not None else _slant(mask),
                              stroke_width=2/max(edge, .01), height_dispersion=dispersion,
                              baseline_drift=baseline_drift, word_count=len(heights),
                              join_error=(sum(expected_joins)-sum(observed_joins))/len(observed_joins)
                              if observed_joins else 0,
                              column_gap=median(gaps) if gaps else 0))
    if not lines:
        raise ValueError("No measurable text for analyzer fitting")

    # Atlas widths are measured at two raster pixels per SVG unit.
    target_width = stroke_width * size * dpi / 14400
    signed_slants, widths, regularities, joins, costs = [], [], [], [], []
    for i, line in enumerate(lines):
        progress = (i+.5)/len(lines)
        care = mood.at(progress)[0] if mood else .65
        target_slant = max(-30, min(30, slant+(direction.at(progress) if direction else 0)))
        slant_error = line["slant"]-target_slant
        width_ratio = line["stroke_width"]/max(target_width, .1)
        # A care target is represented by a range of geometric regularity.
        target_dispersion = .025+.12*(1-care)
        care_error = abs(line["height_dispersion"]-target_dispersion)
        target_drift = .02+.10*(1-care)
        drift_error = abs(line["baseline_drift"]-target_drift)
        cost = (abs(slant_error)/12 + abs(math.log(max(width_ratio, .01)))
                + 3*care_error + 2*drift_error + .5*abs(line["join_error"]))
        line.update(target_slant=round(target_slant, 2), target_care=round(care, 3),
                    target_height_dispersion=round(target_dispersion, 4),
                    target_baseline_drift=round(target_drift, 4), cost=round(cost, 4))
        signed_slants.append(slant_error)
        widths.append(width_ratio)
        joins.append(line["join_error"])
        if line["word_count"] >= 3:
            regularities.append(target_dispersion/max(line["height_dispersion"], .01))
        costs.append(cost)
    legibility, _ = measure_legibility(rasters, words, dpi)
    return dict(loss=round(sum(costs)/len(costs)+legibility/max(1, len(lines)), 5),
                legibility_loss=legibility, median_slant_error=round(median(signed_slants), 3),
                median_width_ratio=round(median(widths), 4),
                median_regularity_ratio=round(median(regularities), 4) if regularities else 1,
                median_join_error=round(median(joins), 4),
                target_stroke_width_px=round(target_width, 3), lines=lines)


def next_controls(previous, measurement):
    """Propose small corrections. The caller accepts them only on measured gain."""
    return dict(fit_slant=max(-12, min(12, previous.get("fit_slant", 0)
                                      + .55*measurement["median_slant_error"])),
                fit_pressure=max(.6, min(1.6, previous.get("fit_pressure", 1)
                                         / max(.5, measurement["median_width_ratio"]))),
                fit_jitter=max(.6, min(1.5, previous.get("fit_jitter", 1)
                                       * max(.7, min(1.3, measurement["median_regularity_ratio"])**.5))),
                fit_joins=max(-.2, min(.2, previous.get("fit_joins", 0)
                                     + .5*measurement.get("median_join_error", 0))))
