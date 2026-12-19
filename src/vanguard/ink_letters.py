"""Generate and load bounded synthetic Cyrillic letter variants."""
import gzip
import hashlib
import html
import io
import json
import math
import random
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

from .handwriting import MAX_BANK_BYTES, MAX_SVGZ_EXPANDED_BYTES, load_glyphs


# Horizontal scale, vertical scale, shear and smooth local displacement.
# These are synthetic drawing styles, not observed writer states.
STYLES = (
    ("neat", .98, 1.02, -.015, .5),
    ("upright", .95, 1.04, .065, .7),
    ("narrow", .86, 1.04, -.04, 1.0),
    ("wide", 1.15, .95, -.02, 1.1),
    ("angular", 1.03, 1.00, -.045, 2.0),
    ("rounded", 1.02, .97, .01, 1.7),
    ("quick", 1.10, .91, -.08, 2.0),
    ("tall", .93, 1.10, -.03, 1.2),
    ("slanted", .97, 1.02, -.105, 1.4),
    ("loose", 1.09, 1.04, .045, 2.2),
)


def cyrillic_letter(key):
    return len(key) == 1 and key.isalpha() and ("а" <= key.lower() <= "я" or key.lower() == "ё")


def _bend_controls(operation, points, current, amount):
    """Move curve handles toward or away from their chord, keeping endpoints fixed."""
    if not amount or current is None or operation not in ("qCurveTo", "curveTo"):
        return points
    end = points[-1]
    degree = len(points)
    controls = []
    for i, point in enumerate(points[:-1], 1):
        chord = tuple(current[k]+(end[k]-current[k])*i/degree for k in (0, 1))
        controls.append(tuple(point[k]+amount*(chord[k]-point[k]) for k in (0, 1)))
    return (*controls, end)


def _draw(paths, advance, baseline, style, rng):
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.svgLib.path import parse_path

    name, sx, sy, shear, bend = style
    rounding = {"angular": .38, "quick": .16, "rounded": -.12}.get(name, 0)
    phase = rng.uniform(-.35, .35)
    result = []
    for path in paths:
        recorded = RecordingPen()
        parse_path(path, recorded)
        output = SVGPathPen(None, ntos=lambda n: f"{n:.3f}".rstrip("0").rstrip(".") or "0")
        current = None
        for operation, points in recorded.value:
            adjusted = _bend_controls(operation, points, current, rounding)
            if points:
                current = points[-1]
            elif operation in ("closePath", "endPath"):
                current = None
            transformed = []
            for point in adjusted:
                if point is None:
                    transformed.append(None)
                    continue
                x, y = point
                t = (x-4)/max(advance, 1)
                # The same smooth deformation is applied to every contour and mark.
                dx = bend * math.sin(math.pi*t) * math.cos((y-baseline)/26 + phase)
                dy = bend * .55 * math.sin(math.tau*t + phase) * math.sin((y-baseline)/24)
                transformed.append((4+(x-4)*sx+shear*(y-baseline)+dx,
                                    baseline+(y-baseline)*sy+dy))
            getattr(output, operation)(*transformed)
        result.append(output.getCommands())
    return result, advance*sx


def _source_metadata(path):
    path = Path(path)
    if path.suffix.lower() == ".svgz":
        with gzip.open(path, "rb") as stream:
            raw = stream.read(MAX_SVGZ_EXPANDED_BYTES+1)
        if len(raw) > MAX_SVGZ_EXPANDED_BYTES:
            raise ValueError("decompressed glyph SVG exceeds 64 MiB")
    else:
        raw = path.read_bytes()
    root = ET.fromstring(raw)
    return ["".join(node.itertext()) for node in root.iter()
            if node.tag.rsplit("}", 1)[-1] == "metadata"]


def generate_letters(source, output, variants=10, seed=0, extra=(), references=(), printed=()):
    if not 1 <= variants <= len(STYLES):
        raise ValueError("letter variants must be between 1 and 10")
    destination = Path(output)
    if destination.suffix.lower() != ".svgz":
        raise ValueError("letter output must use .svgz")
    if destination.exists():
        raise FileExistsError(destination)
    bank = load_glyphs(source, extra)
    reference_bank, print_bank = {}, {}
    for paths, group in ((references, reference_bank), (printed, print_bank)):
        for path in paths:
            for key, options in load_glyphs(path).items():
                if cyrillic_letter(key):
                    group.setdefault(key, []).extend(options)
    keys = sorted(key for key in bank if cyrillic_letter(key))
    if not keys:
        raise ValueError("source has no Cyrillic letters")
    digest = hashlib.sha256()
    metadata = []
    for path in (source, *extra, *references, *printed):
        digest.update(hashlib.sha256(Path(path).read_bytes()).digest())
        metadata.extend(_source_metadata(path))
    rng = random.Random(seed)
    compressed = io.BytesIO()
    size = count = skipped = 0
    with gzip.GzipFile(filename="", fileobj=compressed, mode="wb", mtime=0) as stream:
        def write(value):
            nonlocal size
            data = value.encode("utf-8")
            size += len(data)
            if size > MAX_SVGZ_EXPANDED_BYTES:
                raise ValueError("letter bank exceeds expanded size limit")
            stream.write(data)

        write(f'<svg xmlns="http://www.w3.org/2000/svg" data-origin="synthetic-letter" '
              f'data-source-sha256="{digest.hexdigest()}" data-seed="{seed}">')
        write("<metadata>"+html.escape(json.dumps(metadata, ensure_ascii=False))+"</metadata><defs>")
        for key in keys:
            pools = [list(group.get(key, [])) for group in (bank, reference_bank, print_bank)]
            for pool in pools:
                rng.shuffle(pool)
            for i, style in enumerate(STYLES[:variants]):
                kind = 1 if i in (6, 7) and pools[1] else 2 if i in (8, 9) and pools[2] else 0
                options = pools[kind]
                paths, advance, baseline = options[i % len(options)]
                name = style[0]
                if kind == 2:
                    name = "print-upright" if i == 8 else "print-loose"
                    style = (name, *STYLES[1 if i == 8 else 9][1:])
                shapes, width = _draw(paths, advance, baseline, style, rng)
                if not 1 <= width <= 400 or any(len(d) > 100_000 for d in shapes):
                    skipped += 1
                    continue
                write(f'<symbol data-text="{html.escape(key, quote=True)}" '
                      f'data-origin="synthetic-letter" data-variant-style="{name}" data-source-kind="{kind}" '
                      f'data-advance="{width:.3f}" data-baseline="{baseline}">')
                for d in shapes:
                    write(f'<path d="{d}"/>')
                write("</symbol>")
                count += 1
        write("</defs></svg>")
    data = compressed.getvalue()
    if not count or len(data) > MAX_BANK_BYTES:
        raise ValueError("empty or oversized letter bank")
    with destination.open("xb") as stream:
        stream.write(data)
    return dict(letters=len(keys), variants=count, skipped=skipped, seed=seed,
                compressed_bytes=len(data), output=str(destination.resolve()))


def add_letter_variants(bank, paths):
    """Append synthetic letters after observed forms and return their first indices."""
    starts = {}
    for path in paths:
        for key, options in load_glyphs(path).items():
            if not cyrillic_letter(key):
                raise ValueError("letter variants must contain only Cyrillic letters")
            starts.setdefault(key, len(bank.get(key, [])))
            bank.setdefault(key, []).extend(options)
    return starts

@lru_cache(maxsize=2048)
def extend_descender(path, baseline):
    """Lengthen the lower part of handwritten у without moving its entry stroke."""
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.svgLib.path import parse_path

    recorded = RecordingPen()
    parse_path(path, recorded)
    output = SVGPathPen(None)
    for operation, points in recorded.value:
        transformed = []
        for point in points:
            if point is None:
                transformed.append(None)
            else:
                x, y = point
                distance = max(0, y-(baseline-3))
                transformed.append((x, y+min(5, .28*distance**2/(distance+4))))
        getattr(output, operation)(*transformed)
    return output.getCommands()
