"""Reproducible synthetic benchmark for the Cyrillic handwriting renderer.

No personal scans are read. All sample outlines are generated from a small
procedural stroke alphabet in this file. The script:

1. draws synthetic labeled training pages (letters + train words) and a holdout set;
2. optionally extracts a style profile with the public `document ink-style` step;
3. compares baseline (no guard/forward flags) with an opt-in candidate on held-out
   words across fixed seeds using geometric diagnostics;
4. writes comparison sheets and a JSON result.

Run with the project interpreter and `PYTHONPATH=src` (the script inserts `src`).
"""
import argparse
import json
import math
import random
import statistics
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

SEEDS = (3, 11, 19, 27, 41)
SPLIT_SEED = 20261219
ANSWER_SEED = 9127

# Procedural lowercase Cyrillic skeletons. Coordinates: 100x100 cell, baseline y=75.
SKELETONS = {
    "а": [[(30, 50), (18, 54), (16, 66), (22, 74), (31, 72), (35, 60), (30, 50)],
          [(35, 52), (35, 74), (40, 69)]],
    "д": [[(14, 58), (14, 74), (30, 74), (30, 54), (22, 52), (15, 56)],
          [(12, 48), (34, 46), (36, 74), (28, 90), (20, 92)]],
    "е": [[(18, 62), (26, 52), (34, 56), (28, 64), (18, 68), (18, 74), (28, 76), (36, 70)]],
    "ё": [[(18, 62), (26, 52), (34, 56), (28, 64), (18, 68), (18, 74), (28, 76), (36, 70)],
          [(22, 40), (23, 42)], [(30, 40), (31, 42)]],
    "ж": [[(24, 44), (24, 76)], [(24, 60), (12, 46)], [(24, 60), (38, 46)],
          [(24, 60), (12, 74)], [(24, 60), (38, 74), (40, 70)]],
    "з": [[(16, 48), (30, 46), (34, 54), (24, 60), (34, 66), (30, 74), (16, 72), (36, 70)]],
    "и": [[(16, 46), (16, 74)], [(16, 70), (26, 50), (26, 74)], [(26, 74), (40, 69)]],
    "й": [[(16, 46), (16, 74)], [(16, 70), (26, 50), (26, 74)], [(26, 74), (40, 69)],
          [(18, 42), (22, 38), (28, 38), (32, 42)]],
    "к": [[(18, 46), (18, 74)], [(18, 60), (34, 46)], [(18, 60), (34, 74), (40, 68)]],
    "л": [[(14, 46), (14, 74)], [(14, 52), (28, 44)], [(28, 46), (28, 74), (40, 69)]],
    "м": [[(12, 74), (12, 48)], [(12, 48), (22, 62)], [(22, 62), (32, 46)],
          [(32, 46), (32, 74), (40, 69)]],
    "н": [[(14, 46), (14, 74)], [(30, 46), (30, 74)], [(14, 60), (30, 58)], [(30, 74), (40, 69)]],
    "о": [[(26, 48), (15, 58), (15, 70), (26, 76), (37, 66), (36, 54), (26, 48)]],
    "п": [[(14, 48), (14, 74)], [(14, 48), (32, 46)], [(32, 46), (32, 74), (40, 69)]],
    "р": [[(16, 46), (16, 90)], [(16, 56), (30, 52), (36, 62), (28, 72), (16, 70)]],
    "с": [[(34, 52), (24, 48), (14, 60), (16, 72), (26, 76), (36, 70)]],
    "т": [[(14, 46), (34, 44)], [(20, 46), (20, 74)], [(30, 45), (30, 74), (40, 69)]],
    "у": [[(14, 46), (22, 66)], [(36, 46), (20, 90)], [(20, 90), (14, 94)]],
    "ч": [[(14, 48), (14, 62), (26, 66)], [(30, 44), (30, 74), (40, 69)]],
    "ш": [[(10, 46), (10, 74)], [(22, 46), (22, 74)], [(34, 46), (34, 74)],
          [(10, 74), (34, 74), (40, 69)]],
    "щ": [[(10, 46), (10, 74)], [(22, 46), (22, 74)], [(34, 46), (34, 74)],
          [(10, 74), (34, 74)], [(34, 74), (38, 88), (30, 92)]],
    "ь": [[(16, 46), (16, 74)], [(16, 54), (30, 52), (34, 62), (26, 72), (16, 72)]],
}
LETTERS = sorted(SKELETONS)
TRAIN_WORDS = ["мама", "каша", "луна", "кот", "лес", "день", "чум", "зной", "пар", "тир", "мина", "пила"]
HOLDOUT_WORDS = ["шило", "нос", "щука", "мир", "сон", "тень", "роща", "ёж"]
PAIR_GROUPS = ["иш", "ши", "щш", "лм", "мл", "пт", "тп", "нк", "кн", "ес", "се",
               "ма", "ам", "ун", "ну", "ол", "ло", "ра", "ар", "ет", "те"]


def _vector_bank(path):
    """Write a small synthetic SVG glyph bank from the skeleton alphabet."""
    from vanguard.ink_strokes import pen_stroke

    rng = random.Random(SPLIT_SEED)
    ns = "http://www.w3.org/2000/svg"
    root = ET.Element(f"{{{ns}}}svg")
    for letter in LETTERS:
        symbol = ET.SubElement(root, f"{{{ns}}}symbol",
                               {"data-text": letter, "data-advance": "40", "data-baseline": "75"})
        for stroke in SKELETONS[letter]:
            ET.SubElement(symbol, f"{{{ns}}}path",
                          {"d": pen_stroke(list(stroke), 5.5, rng)})
    ET.ElementTree(root).write(path, encoding="utf-8")


def _draw_sample(draw, sample, origin_x, origin_y, scale, thickness):
    width = max(2, round(thickness * scale))
    for stroke in SKELETONS[sample]:
        points = [(origin_x + x * scale, origin_y + y * scale) for x, y in stroke]
        draw.line(points, fill=0, width=width, joint="curve")
    xs = [x for stroke in SKELETONS[sample] for x, _ in stroke]
    ys = [y for stroke in SKELETONS[sample] for _, y in stroke]
    return (origin_x + min(xs) * scale, origin_y + min(ys) * scale,
            origin_x + max(xs) * scale, origin_y + max(ys) * scale)


def _training_page(image_path, mapping_path):
    """Render labeled synthetic cells (two variants per letter plus train words)."""
    from PIL import Image, ImageDraw

    scale = 0.73
    unit = round(30 * scale)
    width, height = 1600, 760
    page = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(page)
    rng = random.Random(SPLIT_SEED)
    cells = []
    for variant in range(2):
        for letter in LETTERS:
            cells.append(letter)
    cells.extend(TRAIN_WORDS)
    rows, y = [], 24
    while cells:
        x, row = 24, []
        while cells and x < width - 90:
            sample = cells.pop(0)
            thickness = rng.uniform(2.6, 3.4)
            dx = rng.uniform(-0.8, 0.8)
            if len(sample) == 1:
                box = _draw_sample(draw, sample, x + dx, y, scale, thickness)
            else:
                # Draw letters side by side at the observed advance.
                cursor, boxes = x, []
                for letter in sample:
                    boxes.append(_draw_sample(draw, letter, cursor, y, scale, thickness))
                    cursor += 40 * scale
                box = (min(b[0] for b in boxes), min(b[1] for b in boxes),
                       max(b[2] for b in boxes), max(b[3] for b in boxes))
            left, top, right, bottom = box
            row.append([sample, max(1, int(left) - 4), max(1, int(top) - 4),
                        min(width - 1, int(right) + 5), min(height - 1, int(bottom) + 5),
                        round(y + 75 * scale)])
            x = int(right) + 18
        rows.append(row)
        y += 122
    page.save(image_path)
    mapping_path.write_text(json.dumps({"lines": [
        {"image": image_path.name, "unit": unit, "threshold": 150, "words": row}
        for row in rows]}), encoding="utf-8")
    return rows


def _holdout_page(image_path, mapping_path):
    """Render a separate synthetic holdout page that is never used for extraction."""
    from PIL import Image, ImageDraw

    scale, unit = 0.73, 22
    page = Image.new("L", (1400, 220), 255)
    draw = ImageDraw.Draw(page)
    words, x = [], 24
    for sample in HOLDOUT_WORDS:
        cursor, boxes = x, []
        for letter in sample:
            boxes.append(_draw_sample(draw, letter, cursor, 35, scale, 3.0))
            cursor += 40 * scale
        box = (min(b[0] for b in boxes), min(b[1] for b in boxes),
               max(b[2] for b in boxes), max(b[3] for b in boxes))
        words.append([sample, int(box[0]) - 4, int(box[1]) - 4, int(box[2]) + 5,
                      int(box[3]) + 5, round(35 + 75 * scale)])
        x = int(box[2]) + 26
    page.save(image_path)
    mapping_path.write_text(json.dumps({"lines": [
        {"image": image_path.name, "unit": unit, "threshold": 150, "words": words}]}),
        encoding="utf-8")


def _candidate_style(base_style, out_path, forward=False, guard=True):
    tree = ET.parse(base_style)
    root = tree.getroot()
    stats = json.loads(root.attrib["data-style"])
    stats["forward_contacts"] = forward
    stats["bridge_guard"] = guard
    root.set("data-style", json.dumps(stats))
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    out_path.write_bytes(ET.tostring(root, encoding="utf-8"))
    return out_path


def _abs_paths(page):
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.svgLib.path import parse_path

    result = []
    for entry in page:
        d, matrix = entry[0], entry[1]
        pen = SVGPathPen(None)
        parse_path(d, TransformPen(pen, matrix))
        result.append(pen.getCommands())
    return tuple(result)


def _reference_word(word):
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.svgLib.path import parse_path

    ref_bank = _REFERENCE_BANK
    result, cursor = [], 0
    for letter in word:
        paths, advance, baseline = ref_bank[letter][0]
        for d in paths:
            pen = SVGPathPen(None)
            parse_path(d, TransformPen(pen, (1, 0, 0, 1, cursor, 0)))
            result.append(pen.getCommands())
        cursor += advance
    return tuple(result)


def _bridge_diagnostics(bank, modes, size=22):
    from vanguard.ink_geometry import bridge_blocked
    from vanguard.ink_style import join, stroke_contact

    scale = size * 1.16 / 100
    report = {"pairs": len(PAIR_GROUPS), "seeds": len(SEEDS), "attempts": 0,
              "forward_contacts_changed": 0, "modes": {
                  name: {"accepted": 0, "collisions": 0, "clean_joins_retained": 0}
                  for name in modes}}
    for pair_index, pair in enumerate(PAIR_GROUPS):
        a, b = pair[0], pair[1]
        pa, aa, ba = bank[a][0]
        pb, ab, bb = bank[b][0]
        matrix_a = (scale, 0, 0, scale, 0, -ba * scale)
        matrix_b = (scale, 0, 0, scale, aa * scale, -bb * scale)
        shapes = ((pa, matrix_a), (pb, matrix_b))
        for seed in SEEDS:
            report["attempts"] += 1
            contacts = {}
            for forward in (False, True):
                tail = stroke_contact(pa, matrix_a, 1, forward)
                head = stroke_contact(pb, matrix_b, 0, forward)
                contacts[forward] = (tail, head)
            if contacts[False] != contacts[True]:
                report["forward_contacts_changed"] += 1
            tail_base, head_base = contacts[False]
            blocked_base = (bridge_blocked(tail_base, head_base, shapes)
                            if tail_base and head_base else False)
            baseline_bridge = join(tail_base, head_base, size,
                                   random.Random(seed * 1000 + pair_index))
            for name, (forward, guard) in modes.items():
                tail, head = contacts[forward]
                blocked = (lambda p, q: bridge_blocked(p, q, shapes)) if guard else None
                bridge = join(tail, head, size, random.Random(seed * 1000 + pair_index),
                              blocked=blocked)
                if bridge:
                    report["modes"][name]["accepted"] += 1
                    if bridge_blocked(tail, head, shapes):
                        report["modes"][name]["collisions"] += 1
                if name != "baseline" and baseline_bridge and not blocked_base and bridge:
                    report["modes"][name]["clean_joins_retained"] += 1
    baseline = report["modes"]["baseline"]
    baseline["clean_joins_retained"] = baseline["accepted"] - baseline["collisions"]
    return report


def _word_metrics(bank, styles, words, size=22):
    from vanguard.handwriting import layout
    from vanguard.ink_reference import shape_distance, outline_mask

    results = {}
    for name, style in styles.items():
        distances, widths = [], []
        for seed in SEEDS:
            for word in words:
                page = layout({"title": word, "blocks": []}, bank, seed, size, style=style)[0]
                rendered = _abs_paths(page)
                reference = _reference_word(word)
                rendered_mask = outline_mask(tuple(rendered))
                ref_mask = outline_mask(tuple(reference))
                if rendered_mask is not None and ref_mask is not None:
                    distances.append(shape_distance(rendered_mask, ref_mask))
                boxes = [entry for entry in page]
                xs = []
                for d, matrix, *_ in boxes:
                    from fontTools.pens.boundsPen import BoundsPen
                    from fontTools.pens.transformPen import TransformPen
                    from fontTools.svgLib.path import parse_path
                    pen = BoundsPen(None)
                    parse_path(d, TransformPen(pen, matrix))
                    if pen.bounds:
                        xs.extend((pen.bounds[0], pen.bounds[2]))
                if xs:
                    widths.append(max(xs) - min(xs))
        results[name] = {
            "contour_distance_mean": round(statistics.mean(distances), 4) if distances else None,
            "contour_distance_median": round(statistics.median(distances), 4) if distances else None,
            "contour_distance_min": round(min(distances), 4) if distances else None,
            "contour_distance_max": round(max(distances), 4) if distances else None,
            "word_width_mean": round(statistics.mean(widths), 2) if widths else None,
            "word_width_std": round(statistics.pstdev(widths), 2) if len(widths) > 1 else 0,
            "samples": len(distances),
        }
    return results


def _letter_metrics(bank, styles, size=22):
    from vanguard.handwriting import layout
    from vanguard.ink_reference import outline_mask, shape_distance

    references = {letter: outline_mask(tuple(_abs_paths(
        layout({"title": letter, "blocks": []}, _REFERENCE_BANK, 0, size)[0])))
        for letter in LETTERS}
    results = {}
    for name, style in styles.items():
        correct, total, confusions = 0, 0, {}
        for seed in SEEDS:
            for letter in LETTERS:
                page = layout({"title": letter, "blocks": []}, bank, seed, size, style=style)[0]
                mask = outline_mask(tuple(_abs_paths(page)))
                if mask is None:
                    continue
                best = min(LETTERS, key=lambda candidate: shape_distance(
                    mask, references[candidate]) if references[candidate] is not None else math.inf)
                total += 1
                if best == letter:
                    correct += 1
                else:
                    key = f"{letter}->{best}"
                    confusions[key] = confusions.get(key, 0) + 1
        results[name] = {
            "accuracy": round(correct / total, 4) if total else None,
            "correct": correct, "total": total,
            "confusions": dict(sorted(confusions.items(), key=lambda item: -item[1])[:10]),
        }
    return results


def _crop_ink(image):
    gray = image.convert("L").point(lambda c: 255 if c < 245 else 0)
    box = gray.getbbox()
    return image.crop(box) if box else image


def _render_word_png(bank_path, style_path, word, output_dir, name, seed, size=26):
    import io

    from PIL import Image
    from vanguard.handwriting import layout, load_glyphs, load_ink_bank
    from vanguard.ink_png import render_page
    from vanguard.ink_style import read_style

    if style_path is not None:
        bank = load_ink_bank(bank_path, style_path)
        style = read_style(style_path)
    else:
        bank = load_glyphs(bank_path)
        style = None
    page = layout({"title": word, "blocks": []}, bank, seed, size, style=style)[0]
    with Image.open(io.BytesIO(render_page(page, 120))) as image:
        return _crop_ink(image.copy())


def _comparison_sheet(output_dir, reference_bank, base_style, cand_style, words, seed=19):
    from PIL import Image, ImageDraw

    rows = []
    answer_key = {}
    rng = random.Random(ANSWER_SEED)
    for index, word in enumerate(words):
        panels = {
            "source": _render_word_png(reference_bank, None, word, output_dir,
                                       f"source-{index}", seed),
            "baseline": _render_word_png(base_style, base_style, word, output_dir,
                                         f"baseline-{index}", seed),
            "candidate": _render_word_png(cand_style, cand_style, word, output_dir,
                                          f"candidate-{index}", seed),
        }
        order = list(panels)
        rng.shuffle(order)
        answer_key[word] = order
        rows.append([panels[key] for key in order])
    cell_w = max(image.width for row in rows for image in row) + 30
    cell_h = max(image.height for row in rows for image in row) + 30
    sheet = Image.new("RGB", (cell_w * 3, cell_h * len(rows)), (250, 250, 250))
    draw = ImageDraw.Draw(sheet)
    for r, row in enumerate(rows):
        for c, image in enumerate(row):
            x = c * cell_w + (cell_w - image.width) // 2
            y = r * cell_h + (cell_h - image.height) // 2
            sheet.paste(image, (x, y))
        draw.line((0, (r + 1) * cell_h - 1, sheet.width, (r + 1) * cell_h - 1),
                  fill=(220, 220, 220), width=1)
    sheet_path = output_dir / "comparison-sheet.png"
    sheet.save(sheet_path)
    key_path = output_dir / "comparison-key.json"
    key_path.write_text(json.dumps({"seed": ANSWER_SEED, "columns_per_row": answer_key},
                                   ensure_ascii=False, indent=2), encoding="utf-8")
    return sheet_path.name, key_path.name


def run(output, extract=True):
    from vanguard.handwriting import load_glyphs, load_ink_bank
    from vanguard.ink_style import read_style

    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    for name in ("style.svg", "style-guard.svg", "style-forward.svg", "style-candidate.svg",
                 "results.json", "comparison-sheet.png", "comparison-key.json",
                 "reference-bank.svg", "train-page.png", "train-map.json",
                 "holdout-page.png", "holdout-map.json"):
        stale = output / name
        if stale.exists():
            stale.unlink()
    started = time.perf_counter()
    reference_bank_path = output / "reference-bank.svg"
    _vector_bank(reference_bank_path)
    global _REFERENCE_BANK
    _REFERENCE_BANK = load_glyphs(reference_bank_path)
    train_image = output / "train-page.png"
    train_map = output / "train-map.json"
    holdout_image = output / "holdout-page.png"
    holdout_map = output / "holdout-map.json"
    rows = _training_page(train_image, train_map)
    _holdout_page(holdout_image, holdout_map)

    style_path = output / "style.svg"
    if extract:
        from vanguard.ink_style import extract
        extract(train_map, style_path, include_fragments=False)
        # The profile bank must include every holdout letter. Training page supplies them.
        bank = load_ink_bank(style_path)
    else:
        raise ValueError("extraction is required for the public workflow")
    guard_path = _candidate_style(style_path, output / "style-guard.svg", False, True)
    _candidate_style(style_path, output / "style-forward.svg", True, False)
    both_path = _candidate_style(style_path, output / "style-candidate.svg", True, True)
    base_style = read_style(style_path)
    guard_style = read_style(guard_path)
    both_style = read_style(both_path)

    modes = {"baseline": (False, False), "guard_only": (False, True),
             "forward_only": (True, False), "forward_and_guard": (True, True)}
    bridges = _bridge_diagnostics(bank, modes)
    styles = {"baseline": base_style, "guard_only": guard_style,
              "both": both_style}
    words = _word_metrics(bank, styles, HOLDOUT_WORDS)
    letters = _letter_metrics(bank, styles)
    sheet, key = _comparison_sheet(output, reference_bank_path, style_path,
                                   guard_path, HOLDOUT_WORDS)

    # Reproducibility check.
    from vanguard.handwriting import layout
    doc = {"title": HOLDOUT_WORDS[0], "blocks": []}
    first = layout(doc, bank, 19, 22, style=guard_style)
    second = layout(doc, bank, 19, 22, style=guard_style)
    different = layout(doc, bank, 20, 22, style=guard_style)
    reproducible = first == second and first != different

    # Check that exact holdout words and their substrings are not an observed bank key.
    holdout_leaks = [w for w in HOLDOUT_WORDS if w in bank]
    derived_leaks = sorted(key for key in bank if len(key) > 1 and any(
        w.startswith(key) or key in w for w in HOLDOUT_WORDS))

    summary = {
        "seed": SPLIT_SEED,
        "seeds_evaluated": list(SEEDS),
        "split": {"train_pages": ["train-page.png"], "holdout_pages": ["holdout-page.png"],
                  "train_words": TRAIN_WORDS, "holdout_words": HOLDOUT_WORDS,
                  "rule": "holdout page excluded from extraction before profile creation"},
        "samples": {"letters": len(LETTERS), "train_cells": sum(map(len, rows)),
                    "holdout_words": len(HOLDOUT_WORDS)},
        "holdout_leaks_in_bank": holdout_leaks,
        "derived_holdout_keys_in_bank": derived_leaks,
        "bridges": bridges,
        "adopted_candidate": "guard_only",
        "words": words,
        "letters": letters,
        "reproducible": reproducible,
        "comparison_sheet": sheet,
        "comparison_key": key,
        "elapsed_seconds": round(time.perf_counter() - started, 2),
    }
    (output / "results.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=str(ROOT / "research" / "handwriting-rendering"
                                                / "synthetic-benchmark"))
    args = parser.parse_args()
    result = run(args.output)
    print(json.dumps(result, ensure_ascii=False, indent=2))
