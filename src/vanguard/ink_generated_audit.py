"""Build a legibility review from the geometry of rendered text."""

import json
import math
from statistics import median
from pathlib import Path
from tempfile import TemporaryDirectory


def _refine_phrases(raster, entries, scale):
    """Use whitespace in the rendered image to refine whole-phrase word boxes."""
    import numpy as np

    groups = {}
    for entry in entries:
        if entry.get("phrase_id") is not None:
            groups.setdefault(entry["phrase_id"], []).append(entry)
    for group in groups.values():
        if len(group) < 2:
            continue
        x0 = max(0, math.floor(min(e["bbox"][0] for e in group)*scale))
        y0 = max(0, math.floor(min(e["bbox"][1] for e in group)*scale))
        x1 = min(raster.width, math.ceil(max(e["bbox"][2] for e in group)*scale))
        y1 = min(raster.height, math.ceil(max(e["bbox"][3] for e in group)*scale))
        if x1 <= x0 or y1 <= y0:
            continue
        mask = np.asarray(raster.crop((x0, y0, x1, y1)).convert("L")) < 150
        projection = mask.sum(axis=0)
        cuts = [0]
        for entry in group[:-1]:
            expected = entry["bbox"][2]*scale-x0
            radius = max(3, (x1-x0)*.12)
            lo, hi = max(cuts[-1]+2, int(expected-radius)), min(x1-x0-2, int(expected+radius))
            if hi < lo:
                cuts.append(max(cuts[-1]+1, min(x1-x0-1, round(expected))))
                continue
            def cost(x):
                gap = 0
                for direction in (-1, 1):
                    j = x
                    while 0 <= j < len(projection) and projection[j] == 0 and gap < 30:
                        gap += 1
                        j += direction
                return (projection[x]*4 - gap*1.5 + abs(x-expected)*.25)
            cuts.append(min(range(lo, hi+1), key=cost))
        cuts.append(x1-x0)
        for entry, left, right in zip(group, cuts, cuts[1:], strict=False):
            ys, xs = np.nonzero(mask[:, left:right])
            if len(xs):
                entry["bbox"] = [(x0+left+int(xs.min()))/scale, (y0+int(ys.min()))/scale,
                                 (x0+left+int(xs.max())+1)/scale, (y0+int(ys.max())+1)/scale]


def measure_legibility(rasters, words, dpi):
    """Suggest bounded size corrections using the existing auditor's body heights."""
    from .ink_legibility_audit import DEFAULT_THRESHOLDS, _word_analysis

    scale = dpi/72
    by_page = {}
    for word in words:
        if word.get("role") != "formula" and any(c.isalpha() for c in word["text"]):
            by_page.setdefault(word["page"], []).append(dict(word))
    loss, factors = 0.0, {}
    for page, entries in by_page.items():
        raster = rasters[page].convert("L")
        _refine_phrases(raster, entries, scale)
        lines = {}
        for i, entry in enumerate(entries):
            x0, y0, x1, y1 = entry["bbox"]
            box = [max(0, math.floor(x0*scale)), max(0, math.floor(y0*scale)),
                   min(raster.width, math.ceil(x1*scale)), min(raster.height, math.ceil(y1*scale))]
            word = dict(id=str(i), line=str(entry["baseline"]), bbox=box, text=entry["text"])
            metrics, _, _ = _word_analysis(raster.load(), raster.width, raster.height, word, dpi/96,
                                            DEFAULT_THRESHOLDS, 150, 4*(dpi/96)**2)
            if metrics["body_height_px"]:
                lines.setdefault(entry["baseline"], []).append((entry, metrics["body_height_px"]))
        for line in lines.values():
            if len(line) < DEFAULT_THRESHOLDS["min_line_words"]:
                continue
            for index, (entry, height) in enumerate(line):
                neighbors = [h for j, (_, h) in enumerate(line) if j != index]
                ratio = height/median(neighbors)
                loss += max(0, .78-ratio)
                if ratio < .70:
                    key = entry.get("source_word", entry["text"])
                    factors[key] = max(factors.get(key, 1), min(1.3, .80/max(ratio, .1)))
    return round(loss, 5), {key: round(value, 3) for key, value in factors.items()}


def create_review(rasters, words, output, dpi, calibration=None):
    """Run the existing legibility auditor on rendered pages and approximate boxes."""
    from .ink_legibility_audit import run_audit

    output = Path(output).resolve()
    if output.exists() or not output.parent.is_dir():
        raise ValueError("Legibility review output must be a new directory")
    by_page = {}
    for word in words:
        if word.get("role") == "formula" or any(c.isalpha() for c in word["text"]):
            by_page.setdefault(word["page"], {}).setdefault(word["baseline"], []).append(dict(word))
    if not by_page:
        raise ValueError("No text words available for legibility review")
    scale = dpi/72
    with TemporaryDirectory(dir=output.parent) as temp:
        folder = Path(temp)/"review"
        folder.mkdir()
        pages = []
        for page_index, lines in sorted(by_page.items()):
            _refine_phrases(rasters[page_index], [entry for line in lines.values() for entry in line], scale)
            image = f"page-{page_index+1:03d}.png"
            rasters[page_index].save(folder/image, format="PNG", dpi=(dpi, dpi))
            page_lines = []
            for line_index, (_, entries) in enumerate(sorted(lines.items())):
                line_id = f"p{page_index+1}-l{line_index+1}"
                line_words = []
                all_boxes = []
                for word_index, entry in enumerate(entries):
                    x0, y0, x1, y1 = entry["bbox"]
                    box = [max(0, math.floor(x0*scale)), max(0, math.floor(y0*scale)),
                           min(rasters[page_index].width, math.ceil(x1*scale)),
                           min(rasters[page_index].height, math.ceil(y1*scale))]
                    if box[2] <= box[0] or box[3] <= box[1]:
                        continue
                    all_boxes.append(box)
                    if entry.get("role") == "formula":
                        continue
                    line_words.append(dict(id=f"{line_id}-w{word_index+1}", line=line_id,
                                           bbox=box, text=entry["text"]))
                if all_boxes:
                    box = [min(b[0] for b in all_boxes), min(b[1] for b in all_boxes),
                           max(b[2] for b in all_boxes), max(b[3] for b in all_boxes)]
                    page_lines.append(dict(id=line_id, bbox=box, words=line_words))
            pages.append(dict(id=f"page-{page_index+1}", image=image, dpi=dpi, lines=page_lines))
        manifest = {"pages": pages}
        (folder/"manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        if calibration is not None:
            (folder/"calibration.json").write_text(json.dumps(calibration, ensure_ascii=False, indent=2),
                                                   encoding="utf-8")
        (folder/"README.txt").write_text(
            "Boxes come from rendered geometry. Whole-phrase boundaries are estimated from whitespace. "
            "Formulas are included as line regions; graphs and formulas are excluded from word-level review. "
            "Inspect overlays manually.\n",
            encoding="utf-8")
        run_audit(folder/"manifest.json", folder/"report")
        folder.rename(output)
    return str(output)
