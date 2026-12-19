"""Measure annotated lines and keep their original connected shapes."""
import json
import math
from collections import defaultdict
import statistics
import tempfile
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

from .glyphs import build_bank


def extract(mapping, output, include_fragments=False, thin=0, include_phrases=False):
    from PIL import Image

    if thin not in (0, 1, 2, 3):
        raise ValueError("Ink thinning must be 0..3 pixels")
    mapping = Path(mapping).resolve()
    if mapping.stat().st_size > 1024 * 1024:
        raise ValueError("Style map exceeds 1 MiB")
    data = json.loads(mapping.read_text("utf-8-sig"))
    if not 1 <= sum(len(row["words"]) for row in data["lines"]) <= 500:
        raise ValueError("Expected 1..500 labeled samples")
    pairs = defaultdict(list)
    entries, gaps, widths, slopes, breaks = [], [], [], [], []
    letter_samples = []
    observed = []
    phrase_candidates = []
    from .ink_profile import sample_lines
    pen_lines = sample_lines(data.get("strokes", []), mapping.parent)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for row in data["lines"]:
            path = (mapping.parent / row["image"]).resolve()
            if not path.is_relative_to(mapping.parent):
                raise ValueError("Keep scans beside the map")
            unit = row["unit"]
            if not 4 <= unit <= 500:
                raise ValueError("Expected lowercase height in pixels")
            centers = []
            last = None
            with Image.open(path) as source:
                if source.width * source.height > 40000000:
                    raise ValueError("Scan exceeds 40 megapixels")
                image = source.convert("L")
            for key, x, y, r, b, baseline in row["words"]:
                if not (0 <= x < r <= image.width and 0 <= y < b <= image.height):
                    raise ValueError(f"Bad crop for {key}")
                crop = image.crop((x, y, r, b))
                threshold = row.get("threshold", 160)
                crop = crop.resize((crop.width*2, crop.height*2), Image.Resampling.BICUBIC)
                crop = crop.point(lambda c: 0 if c < threshold else 255)
                bounds = crop.point(lambda c: 255-c).getbbox()
                if not bounds:
                    raise ValueError(f"No ink for {key}")
                left, top, right, bottom = bounds
                if last is not None and x + left/2 > last:
                    gaps.append((x + left/2 - last) / unit)
                last = x + right/2
                centers.append((x + (left+right)/4, baseline))
                if len(key) >= 3:
                    widths.append((right-left) / (2 * unit * len(key)))
                    if key.islower() and all("а" <= c <= "я" or c == "ё" for c in key):
                        letter_samples.append((key, (right-left)/(2*unit)))
                    occupied = crop.point(lambda c: 255-c).getprojection()[0][left:right]
                    from .ink_connections import boundary_observations
                    for pair, joined in boundary_observations(key, occupied):
                        pairs[pair].append(joined)
                    breaks.append(min(1, sum(a and not b for a, b in zip(occupied, occupied[1:]))
                                      / (len(key)-1)))
                name = f"{len(entries)}.png"
                if include_fragments:
                    observed.append((key, crop, unit*2, (baseline-y)*2))
                crop.save(folder / name)
                entries.append(dict(text=key, image=name,
                                    height=min(70, max(10, 31*(bottom-top)/(2*unit))),
                                    descent=min(23, max(0, 31*(bottom/2+y-baseline)/unit))))
            if include_phrases:
                from .ink_phrases import phrase_samples
                phrase_candidates.extend(phrase_samples(image, row, folder, len(phrase_candidates)))
            if len(centers) >= 2:
                distance = centers[-1][0] - centers[0][0]
                if distance > 5 * unit:
                    slopes.append((centers[-1][1]-centers[0][1])/distance)
        if not widths or not gaps or not slopes:
            raise ValueError("Mark at least one line with several spaced words")
        fragment_count = 0
        if include_fragments:
            from .ink_fragments import fragments
            extra = fragments(observed, folder, min(120, 500-len(entries)))
            entries.extend(extra)
            fragment_count = len(extra)
        fragment_keys = sorted({entry["text"] for entry in entries[-fragment_count:]}) if fragment_count else []
        phrase_count = 0
        if include_phrases:
            from .ink_phrases import choose_phrases
            phrases = choose_phrases(phrase_candidates, min(100, 500-len(entries)))
            entries.extend(phrases)
            phrase_count = len(phrases)
        if thin:
            for entry in entries:
                entry["thin"] = thin
                entry["preserve_joins"] = True
        manifest = folder / "manifest.json"
        manifest.write_text(json.dumps({"glyphs": entries}), "utf-8")
        svg = folder / "style.svg"
        build_bank(manifest, svg)
        stats = dict(width=statistics.median(widths), space=statistics.median(gaps),
                     slopes=slopes, breaks=statistics.mean(breaks), samples=len(entries),
                     fragments=fragment_count, phrases=phrase_count, fragment_keys=fragment_keys, pen_lines=pen_lines,
                     pairs={key: round(statistics.mean(v), 3) for key, v in pairs.items()},
                     pair_counts={key: [sum(v), len(v)] for key, v in pairs.items()})
        if len({word for word, _ in letter_samples}) >= 8:
            from .ink_fragments import width_model

            stats["letter_widths"] = width_model(letter_samples)
        root = ET.parse(svg)
        root.getroot().set("data-style", json.dumps(stats))
        from .handwriting import MAX_BANK_BYTES

        ET.register_namespace("", "http://www.w3.org/2000/svg")
        serialized = ET.tostring(root.getroot(), encoding="utf-8")
        if len(serialized) > MAX_BANK_BYTES:
            raise ValueError("Split the style into smaller maps")
        with Path(output).open("xb") as stream:
            stream.write(serialized)
    return {**stats, "pairs": len(pairs)}


def read_style(path):
    stats = json.loads(ET.parse(path).getroot().attrib["data-style"])
    return dict(width=max(.6, min(1.35, stats["width"])), space=max(.5, min(1.8, stats["space"])),
                slopes=[max(-.04, min(.04, s)) for s in stats["slopes"]] or [0],
                breaks=max(.1, min(.65, stats["breaks"])), pairs=stats.get("pairs", {}),
                pair_counts=stats.get("pair_counts"), fragment_keys=set(stats.get("fragment_keys", [])),
                pen_lines=stats.get("pen_lines", []), letter_widths=stats.get("letter_widths", {}),
                forward_contacts=bool(stats.get("forward_contacts", False)),
                bridge_guard=bool(stats.get("bridge_guard", False)))


@lru_cache(maxsize=2048)
def edges(path, forward=False):
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.svgLib.path import parse_path

    pen = RecordingPen()
    parse_path(path, pen)
    points = []
    current = origin = None
    for op, args in pen.value:
        if op == "moveTo":
            current = origin = args[0]
            continue
        if current is None:
            continue
        if op == "closePath":
            controls = [current, origin]
        elif op in ("lineTo", "qCurveTo", "curveTo"):
            controls = [current, *args]
        else:
            continue
        degree = len(controls) - 1
        samples = 1 if degree == 1 else 4
        for i in range(1, samples + 1):
            t = i / samples
            x, y = (sum(math.comb(degree, j) * (1-t)**(degree-j) * t**j * p[k]
                        for j, p in enumerate(controls)) for k in (0, 1))
            tx, ty = (degree * sum(math.comb(degree-1, j) * (1-t)**(degree-1-j) * t**j *
                                   (controls[j+1][k]-controls[j][k])
                                   for j in range(degree)) for k in (0, 1))
            if 52 <= y <= 75 and abs(tx) > 1e-5:
                points.append((x, y, tx, ty))
        current = controls[-1]
    if not points:
        return None
    pool = points
    if forward:
        # Prefer the branch where the pen travels in the writing direction.
        rightward = [p for p in points if p[2] > 0]
        if rightward:
            pool = rightward
    contacts = []
    for side in (-1, 1):
        extreme = min(p[0] for p in pool) if side == -1 else max(p[0] for p in pool)
        candidates = [p for p in pool if abs(p[0]-extreme) <= 6]
        contacts.append(min(candidates, key=lambda p: abs(p[0]-extreme) + 3*abs(p[3]/p[2])))
    return tuple(contacts)


def contact(path, matrix, side, forward=False):
    pair = edges(path, forward)
    if not pair:
        return None
    x, y, tx, ty = pair[side]
    a, b, c, d, e, f = matrix
    dx, dy = a*tx+c*ty, b*tx+d*ty
    slope = max(-0.9, min(0.9, dy/dx)) if abs(dx) > 1e-6 else 0
    return a*x+c*y+e, b*x+d*y+f, slope


def stroke_contact(paths, matrix, side, forward=False):
    """Find the outer writing stroke while ignoring small detached marks."""
    candidates = []
    for path in paths:
        pair = edges(path, forward)
        if pair:
            span = pair[1][0] - pair[0][0]
            candidates.append((span, path, pair))
    if not candidates:
        return None
    largest = max(item[0] for item in candidates)
    writing = [item for item in candidates if item[0] >= max(2, largest*.35)]
    if not writing:
        writing = candidates
    _, outer, _ = (min(writing, key=lambda item: item[2][0][0]) if side == 0 else
                   max(writing, key=lambda item: item[2][1][0]))
    return contact(outer, matrix, side, forward)


def join(start, end, size, rng, max_gap=.25, blocked=None):
    if not start or not end:
        return None
    x, y, m1 = start
    dx, dy = end[0]-x, end[1]-y
    if (not 0 < dx < size*max_gap or abs(dy) > min(size*.13, max(size*.06, dx*.75))
            or abs(m1-end[2]) > 1.2):
        return None
    if blocked is not None and blocked(start, end):
        return None
    overlap = min(size*.012, dx*.22)
    x -= overlap
    y -= m1*overlap
    dx += 2*overlap
    dy += (m1+end[2])*overlap
    t = size*rng.uniform(.035, .049)
    a, b = dx*rng.uniform(.23,.36), dx*rng.uniform(.23,.36)
    h, k = m1*a, dy-end[2]*b
    return (f"M0 {-t*.6} C{a} {h-t*.4} {dx-b} {k-t*.45} {dx} {dy-t*.55} "
            f"L{dx} {dy+t*.55} C{dx-b} {k+t*.65} {a} {h+t*.4} 0 {t*.6}Z",
            (1, 0, 0, 1, x, y))
