"""Generate explicitly synthetic Cyrillic letterforms from editable pen paths.

Paths describe pen centerlines. The output contains filled SVG outlines, with
advance and vertical proportions fitted to a local source bank.
"""

import gzip
import hashlib
import html
import io
import math
import random
from pathlib import Path
from statistics import median

from .handwriting import MAX_BANK_BYTES, MAX_SVGZ_EXPANDED_BYTES, load_glyphs
from .ink_reference import outline_bounds

# Coordinates use a 48-unit writing body. Separate M commands lift the pen.
CURSIVE = {
    "а": "M27 13 C20 7 6 16 6 34 C6 48 16 48 26 17 L24 40 Q23 50 34 39",
    "б": "M29 -4 Q12 0 8 21 C1 39 7 49 17 47 C32 44 31 17 19 16 Q10 15 7 29 M26 40 Q29 44 34 38",
    "в": "M7 39 Q20 20 23 3 C25 -9 12 -5 11 11 Q9 27 9 44 C22 48 32 35 27 28 Q21 23 12 33 M27 39 L34 37",
    "г": "M4 40 Q11 31 14 15 Q19 12 22 17 Q26 20 30 14 Q21 27 21 41 Q22 48 34 38",
    "д": "M27 15 C17 9 6 18 7 34 Q8 45 19 40 Q25 35 28 16 Q27 43 23 56 C19 72 8 68 8 59 Q10 51 35 39",
    "е": "M4 38 Q25 33 24 20 C22 9 9 16 8 31 Q5 50 19 46 Q28 43 35 37",
    "ё": "M4 38 Q25 33 24 20 C22 9 9 16 8 31 Q5 50 19 46 Q28 43 35 37 M13 5 L13 6 M23 4 L23 5",
    "ж": "M4 41 Q12 36 18 15 Q16 31 10 46 M16 32 Q24 19 30 13 M26 17 Q21 37 22 46 M24 30 Q31 41 36 39",
    "з": "M6 22 Q14 10 24 14 Q33 20 18 29 Q32 27 27 40 Q23 50 12 48 Q8 47 7 43 M25 42 Q29 43 35 37",
    "и": "M4 40 Q10 34 14 15 Q8 39 11 45 Q16 49 29 15 Q23 39 27 45 Q30 47 35 38",
    "й": "M4 40 Q10 34 14 15 Q8 39 11 45 Q16 49 29 15 Q23 39 27 45 Q30 47 35 38 M15 5 Q21 10 27 3",
    "к": "M5 42 Q12 31 17 12 Q14 28 10 46 M13 32 Q24 15 32 14 Q31 22 17 31 Q24 47 35 38",
    "л": "M3 42 Q9 51 15 21 Q20 7 24 17 Q24 32 27 43 Q30 49 36 38",
    "м": "M3 41 Q10 28 13 16 Q9 38 11 45 Q16 42 23 17 Q18 40 22 44 Q26 43 34 16 Q30 37 33 44 Q35 46 39 38",
    "н": "M4 41 Q10 31 15 15 Q10 36 11 45 M12 31 Q21 28 28 17 Q23 39 27 45 Q30 47 36 38",
    "о": "M25 14 C14 10 5 23 6 36 C7 48 20 49 27 34 Q34 19 25 14 Q19 11 17 18 Q22 28 34 37",
    "п": "M3 41 Q11 29 14 16 Q9 37 11 45 M12 32 Q20 15 29 15 Q33 16 28 34 Q24 48 35 38",
    "р": "M4 40 Q11 31 16 14 L8 64 M13 36 Q21 10 28 15 Q36 19 29 34 Q23 46 13 43 Q24 47 35 38",
    "с": "M28 19 Q24 11 15 15 C5 20 4 38 10 44 Q17 51 35 38",
    "т": "M3 41 Q10 30 14 15 Q9 37 11 45 Q17 40 23 16 Q18 39 22 45 Q27 41 34 16 Q30 38 34 44 Q37 46 41 38",
    "у": "M4 39 Q11 31 15 15 Q9 39 14 44 Q20 47 29 16 Q25 42 20 57 Q15 70 7 64 Q4 59 12 52 Q23 45 36 38",
    "ф": "M23 -5 L15 64 M19 16 C6 10 2 31 7 40 Q14 51 23 40 C37 51 42 30 36 19 Q29 9 19 16 M33 40 L43 37",
    "х": "M7 17 Q13 12 17 29 Q23 51 34 39 M31 15 Q23 18 7 45",
    "ц": "M4 40 Q10 31 14 15 Q8 39 12 45 Q18 47 28 15 Q24 40 28 44 Q33 46 35 40 L32 56",
    "ч": "M11 16 Q5 34 13 34 Q20 35 29 15 Q24 39 28 45 Q31 47 36 38",
    "ш": "M3 41 Q10 30 14 15 Q9 37 11 45 Q17 40 23 16 Q18 39 22 45 Q27 41 34 16 Q30 38 34 44 Q37 46 41 38",
    "щ": "M3 41 Q10 30 14 15 Q9 37 11 45 Q17 40 23 16 Q18 39 22 45 Q27 41 34 16 Q30 38 34 44 Q37 46 41 40 L38 56",
    "ъ": "M5 18 Q12 14 17 15 Q13 27 10 43 C24 50 32 38 28 30 Q22 24 13 35 M28 41 L36 37",
    "ы": "M14 15 Q9 31 8 43 C19 50 27 38 23 30 Q19 25 11 34 M32 15 Q26 38 30 44 Q33 47 40 38",
    "ь": "M15 15 Q10 31 9 43 C22 50 31 38 27 30 Q23 25 12 34 M27 40 Q30 44 36 38",
    "э": "M7 21 Q18 7 26 17 C35 29 25 49 12 46 Q7 45 5 41 M13 31 L29 29",
    "ю": "M4 40 Q10 29 14 15 Q10 33 10 44 M11 31 L20 30 M31 14 C21 11 17 25 18 36 Q20 49 30 45 C41 39 42 19 31 14",
    "я": "M29 15 C14 9 6 21 9 29 Q12 36 24 30 Q18 39 6 46 M29 14 Q23 38 28 44 Q31 47 36 38",
}

# Alternative letter construction used in print-like writing.
PRINT = {
    "а": "M26 17 C14 10 5 22 6 35 Q8 50 20 43 Q26 39 27 16 M27 16 L26 43 Q29 47 35 39",
    "б": "M29 0 Q20 6 12 7 Q6 19 6 34 C6 51 26 51 29 34 Q32 17 19 17 Q10 17 6 31",
    "в": "M9 16 L8 45 C36 48 33 30 12 30 C35 29 31 12 9 16",
    "г": "M8 45 L9 16 Q19 14 30 16",
    "д": "M4 48 L17 15 L29 46 M3 46 L33 46 M4 46 L3 55 M32 46 L33 55",
    "е": "M28 22 Q23 13 15 16 C4 21 4 40 15 45 Q23 49 30 40 M7 30 L27 30",
    "ё": "M28 22 Q23 13 15 16 C4 21 4 40 15 45 Q23 49 30 40 M7 30 L27 30 M12 7 L12 8 M23 7 L23 8",
    "ж": "M17 15 L17 46 M4 16 L16 31 L3 46 M31 16 L18 31 L33 46",
    "з": "M7 19 Q22 10 28 19 Q33 28 17 30 Q32 31 28 40 Q24 49 7 43",
    "и": "M8 15 L7 45 L29 16 L29 45",
    "й": "M8 15 L7 45 L29 16 L29 45 M13 5 Q19 11 26 4",
    "к": "M8 15 L8 45 M29 16 L9 32 L31 45",
    "л": "M4 46 L18 15 L31 45",
    "м": "M5 45 L8 16 L19 35 L30 16 L34 45",
    "н": "M8 15 L8 45 M29 15 L29 45 M8 30 L29 30",
    "о": "M18 15 C3 15 2 44 17 46 C34 48 35 16 18 15 Z",
    "п": "M8 45 L8 16 L29 16 L29 45",
    "р": "M8 64 L8 16 C36 10 36 34 8 32",
    "с": "M29 20 C19 9 5 17 5 31 C5 47 20 50 29 41",
    "т": "M4 16 L33 16 M19 16 L18 45",
    "у": "M5 16 L18 43 M31 16 Q22 43 12 64",
    "ф": "M19 3 L19 61 M19 17 C0 12 0 45 19 43 C39 48 39 12 19 17",
    "х": "M6 16 L30 45 M30 16 L6 45",
    "ц": "M8 16 L8 44 L29 44 L29 16 M29 44 L32 55",
    "ч": "M8 16 L8 27 Q14 35 28 29 M29 16 L29 45",
    "ш": "M5 16 L5 45 L33 45 L33 16 M19 16 L19 45",
    "щ": "M5 16 L5 45 L33 45 L33 16 M19 16 L19 45 M33 45 L36 55",
    "ъ": "M3 16 L12 16 L12 45 C38 48 38 26 12 29",
    "ы": "M7 16 L7 45 C29 48 29 27 7 29 M34 16 L34 45",
    "ь": "M8 16 L8 45 C35 49 35 26 8 29",
    "э": "M6 20 C18 10 31 18 31 31 C31 46 17 50 6 41 M13 30 L30 30",
    "ю": "M6 16 L6 45 M6 30 L18 30 M26 15 C12 15 12 45 26 46 C41 47 41 15 26 15 Z",
    "я": "M29 45 L29 16 C2 10 1 32 28 32 M21 32 L6 45",
}

CAPS = {
    "А": "M3 48 L18 0 L34 48 M9 31 L28 31", "Б": "M30 0 L8 0 L8 48 C39 50 39 23 8 25",
    "В": "M8 48 L8 0 C37 -3 37 22 9 23 C39 22 40 49 8 48",
    "Г": "M8 48 L8 0 L32 0", "Д": "M3 48 L17 0 L31 48 M2 48 L35 48 M3 48 L3 56 M34 48 L34 56",
    "Е": "M32 0 L8 0 L8 48 L32 48 M8 23 L27 23", "Ё": "M32 0 L8 0 L8 48 L32 48 M8 23 L27 23 M13 -7 L13 -6 M25 -7 L25 -6",
    "Ж": "M18 0 L18 48 M3 0 L18 24 L2 48 M33 0 L18 24 L34 48",
    "З": "M5 4 C34 -9 40 18 19 23 C42 27 34 55 5 44",
    "И": "M8 0 L8 48 L31 0 L31 48", "Й": "M8 0 L8 48 L31 0 L31 48 M13 -8 Q20 -1 27 -9",
    "К": "M8 0 L8 48 M32 0 L8 25 L34 48", "Л": "M3 48 L18 0 L34 48",
    "М": "M4 48 L7 0 L20 30 L32 0 L36 48", "Н": "M8 0 L8 48 M31 0 L31 48 M8 24 L31 24",
    "О": "M19 0 C-1 0 0 48 19 48 C40 48 40 0 19 0 Z", "П": "M8 48 L8 0 L31 0 L31 48",
    "Р": "M8 48 L8 0 C40 -5 40 27 8 24", "С": "M33 5 C12 -12 1 9 3 26 C5 48 20 55 34 42",
    "Т": "M2 0 L35 0 M19 0 L18 48", "У": "M3 0 L20 30 M34 0 Q23 34 9 48",
    "Ф": "M19 -3 L19 52 M19 6 C-2 0 -2 41 19 39 C42 44 42 1 19 6",
    "Х": "M4 0 L34 48 M34 0 L4 48", "Ц": "M8 0 L8 48 L31 48 L31 0 M31 48 L35 57",
    "Ч": "M7 0 L7 20 Q16 31 30 23 M31 0 L31 48", "Ш": "M5 0 L5 48 L34 48 L34 0 M20 0 L20 48",
    "Щ": "M5 0 L5 48 L34 48 L34 0 M20 0 L20 48 M34 48 L38 57",
    "Ъ": "M2 0 L12 0 L12 48 C42 51 42 21 12 24", "Ы": "M6 0 L6 48 C35 51 35 22 6 24 M37 0 L37 48",
    "Ь": "M8 0 L8 48 C39 52 39 22 8 24", "Э": "M4 5 C27 -10 39 7 37 26 C35 47 20 55 4 43 M14 24 L37 24",
    "Ю": "M5 0 L5 48 M5 24 L18 24 M29 0 C12 0 12 48 29 48 C46 48 46 0 29 0 Z",
    "Я": "M31 48 L31 0 C-2 -5 -1 25 29 25 M22 25 L4 48",
}


def _stroke_paths(path, width, phase):
    """Expand centerline curves into closed, variable-width polygonal strokes."""
    from fontTools.pens.basePen import BasePen
    from fontTools.svgLib.path import parse_path

    class Flatten(BasePen):
        def __init__(self):
            super().__init__(None)
            self.lines, self.line = [], []

        def _moveTo(self, p):
            if self.line:
                self.lines.append(self.line)
            self.line = [p]

        def _lineTo(self, p):
            self.line.append(p)

        def _qCurveToOne(self, q, p):
            a = self.line[-1]
            for i in range(1, 13):
                t = i/12
                self.line.append(tuple((1-t)**2*a[k]+2*(1-t)*t*q[k]+t*t*p[k] for k in (0, 1)))

        def _curveToOne(self, b, c, d):
            a = self.line[-1]
            for i in range(1, 17):
                t = i/16
                self.line.append(tuple((1-t)**3*a[k]+3*(1-t)**2*t*b[k]+3*(1-t)*t*t*c[k]+t**3*d[k]
                                       for k in (0, 1)))

        def _closePath(self):
            if self.line and self.line[-1] != self.line[0]:
                self.line.append(self.line[0])

        def _endPath(self):
            pass

    pen = Flatten()
    parse_path(path, pen)
    if pen.line:
        pen.lines.append(pen.line)
    paths = []
    for line in pen.lines:
        line = [p for i, p in enumerate(line) if not i or p != line[i-1]]
        if len(line) < 2:
            continue
        closed = line[0] == line[-1]
        left, right = [], []
        directions = []
        for i, (x, y) in enumerate(line):
            before, after = line[max(0, i-1)], line[min(len(line)-1, i+1)]
            if closed and i in (0, len(line)-1):
                before, after = line[-2], line[1]
            dx, dy = after[0]-before[0], after[1]-before[1]
            norm = math.hypot(dx, dy) or 1
            radius = width/2*(.88+.12*math.sin(phase+i*.17))
            nx, ny = -dy/norm*radius, dx/norm*radius
            left.append((x+nx, y+ny))
            right.append((x-nx, y-ny))
            directions.append((dx/norm, dy/norm))

        def cap(center, edge, tangent, sign):
            nx, ny = edge[0]-center[0], edge[1]-center[1]
            radius = math.hypot(nx, ny)
            return [(center[0]+nx*math.cos(t)+sign*tangent[0]*radius*math.sin(t),
                     center[1]+ny*math.cos(t)+sign*tangent[1]*radius*math.sin(t))
                    for t in (math.pi*i/8 for i in range(1, 8))]

        if closed:
            polygon = left + list(reversed(right))
        else:
            polygon = (left + cap(line[-1], left[-1], directions[-1], 1)
                       + list(reversed(right)) + cap(line[0], right[0], directions[0], -1))
        paths.append("M"+" L".join(f"{x:.2f} {y:.2f}" for x, y in polygon)+" Z")
    return paths


def generate_stroke_bank(source, output, variants=2, seed=0, calibration=None):
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.svgLib.path import parse_path

    target = Path(output)
    if target.suffix.lower() != ".svgz" or target.exists():
        raise ValueError("output must be a new .svgz file")
    if isinstance(variants, bool) or not isinstance(variants, int) or not 1 <= variants <= 4:
        raise ValueError("variants must be in 1..4")
    bank = load_glyphs(source)
    photo = load_glyphs(calibration) if calibration else {}
    rng = random.Random(seed)
    digest = hashlib.sha256(Path(source).read_bytes()).hexdigest()
    data = io.BytesIO()
    count = expanded = 0
    with gzip.GzipFile(filename="", fileobj=data, mode="wb", mtime=0) as stream:
        def write(value):
            nonlocal expanded
            value = value.encode("utf-8")
            expanded += len(value)
            if expanded > MAX_SVGZ_EXPANDED_BYTES:
                raise ValueError("stroke bank exceeds expanded size limit")
            stream.write(value)

        write(f'<svg xmlns="http://www.w3.org/2000/svg" data-origin="synthetic-stroke" '
              f'data-source-sha256="{digest}" data-seed="{seed}"><defs>')
        for key in sorted(bank):
            if key not in CURSIVE and key not in CAPS:
                continue
            forms = bank[key]
            boxes = [outline_bounds(tuple(paths)) for paths, _, _ in forms]
            boxes = [box for box in boxes if box]
            if not boxes:
                continue
            advance = median(f[1] for f in forms)
            baseline = median(f[2] for f in forms)
            x0, y0, x1, y1 = (median(b[i] for b in boxes) for i in range(4))
            photo_boxes = [outline_bounds(tuple(paths)) for paths, _, _ in photo.get(key, [])]
            photo_boxes = [box for box in photo_boxes if box]
            if photo_boxes:
                # Blend observed proportions conservatively. Photo boxes are
                # already normalized to the same 75-unit baseline convention.
                px0, py0, px1, py1 = (median(b[i] for b in photo_boxes) for i in range(4))
                x0, y0, x1, y1 = (.7*x0+.3*px0, .7*y0+.3*py0,
                                  .7*x1+.3*px1, .7*y1+.3*py1)
            for family, dictionary in (("cursive", CURSIVE if key in CURSIVE else CAPS),
                                       ("print", PRINT if key in PRINT else CAPS)):
                skeleton = dictionary[key]
                for _ in range(variants):
                    paths = _stroke_paths(skeleton, rng.uniform(2.6, 3.4), rng.uniform(0, math.tau))
                    box = outline_bounds(tuple(paths))
                    if not box or x1 <= x0 or y1 <= y0:
                        continue
                    a, b, c, d = box
                    sx, sy = (x1-x0)/(c-a), (y1-y0)/(d-b)
                    transform = (sx, 0, 0, sy, x0-sx*a, y0-sy*b)
                    write(f'<symbol data-text="{html.escape(key, quote=True)}" data-letterform="{family}" '
                          f'data-advance="{advance:g}" data-baseline="{baseline:g}">')
                    for path in paths:
                        pen = SVGPathPen(None, ntos=lambda n: f"{n:.2f}".rstrip("0").rstrip(".") or "0")
                        parse_path(path, TransformPen(pen, transform))
                        write(f'<path d="{pen.getCommands()}"/>')
                    write("</symbol>")
                    count += 1
        write("</defs></svg>")
    content = data.getvalue()
    if not count or len(content) > MAX_BANK_BYTES:
        raise ValueError("empty or oversized stroke bank")
    with target.open("xb") as stream:
        stream.write(content)
    return {"output": str(target.resolve()), "forms": count, "origin": "synthetic-stroke", "seed": seed,
            "calibrated_letters": sum(key in CURSIVE or key in CAPS for key in photo)}


def apply_stroke_bank(bank, source, family):
    """Use a selected synthetic family for letters, retaining other bank entries."""
    import xml.etree.ElementTree as ET

    if family not in ("cursive", "print", "mixed"):
        raise ValueError("letterform must be cursive, print or mixed")
    forms = load_glyphs(source)
    if Path(source).suffix.lower() == ".svgz":
        with gzip.open(source, "rb") as stream:
            raw = stream.read(MAX_SVGZ_EXPANDED_BYTES+1)
    else:
        raw = Path(source).read_bytes()
    root = ET.fromstring(raw)
    if root.get("data-origin") != "synthetic-stroke":
        raise ValueError("stroke bank requires synthetic-stroke provenance")
    indices, selected = {}, {}
    for symbol in root.iter("{http://www.w3.org/2000/svg}symbol"):
        key, kind = symbol.get("data-text"), symbol.get("data-letterform")
        index = indices.get(key, 0)
        indices[key] = index+1
        if kind == family or family == "mixed" and kind in ("cursive", "print"):
            selected.setdefault(key, []).append(forms[key][index])
    for key, options in selected.items():
        bank[key] = options if family != "mixed" else [*bank.get(key, []), *options]
    return len(selected)
