"""Generate a local, reproducible bank of synthetic handwriting variants."""

import gzip
import hashlib
import html
import io
import math
import random
from pathlib import Path

from .handwriting import MAX_BANK_BYTES, MAX_SVGZ_EXPANDED_BYTES, load_glyphs


def _format(value):
    return f"{value:.2f}".rstrip("0").rstrip(".") or "0"


def _variant(recorded, advance, baseline, rng, phrase):
    from fontTools.pens.svgPathPen import SVGPathPen

    sx, sy = rng.uniform(.97, 1.035), rng.uniform(.96, 1.04)
    shear = rng.uniform(-.035, .035)
    bend_x = rng.uniform(.65, 1.5) * (1.4 if phrase else 1)
    bend_y = rng.uniform(-1.5, 1.5)
    phase = rng.uniform(0, math.tau)
    output_paths = []
    for path in recorded:
        output = SVGPathPen(None, ntos=_format)
        for operation, points in path:
            adjusted = []
            for point in points:
                if point is None:
                    adjusted.append(None)
                    continue
                x, y = point
                t = (x-4)/max(advance, 1)
                dx = bend_x*math.sin(math.tau*t+phase)*math.sin((y-baseline)*math.pi/75)
                dy = bend_y*math.sin(math.pi*t)
                adjusted.append((4+(x-4)*sx+shear*(y-baseline)+dx,
                                 baseline+(y-baseline)*sy+dy))
            getattr(output, operation)(*adjusted)
        output_paths.append(output.getCommands())
    return output_paths, advance*sx


def augment(source, output, variants=2, seed=0, extra=(), letters_only=False, references=(), printed=()):
    """Write synthetic SVG outlines to a new compressed bank without modifying the source."""
    if letters_only:
        from .ink_letters import generate_letters
        return generate_letters(source, output, variants, seed, extra, references, printed)
    if references or printed:
        raise ValueError("letter reference banks require letters-only mode")
    if not 1 <= variants <= 4:
        raise ValueError("variants must be between 1 and 4")
    destination = Path(output)
    if destination.suffix.lower() != ".svgz":
        raise ValueError("synthetic bank output must use .svgz")
    if destination.exists():
        raise FileExistsError(destination)
    try:
        from fontTools.pens.recordingPen import RecordingPen
        from fontTools.svgLib.path import parse_path
    except ImportError as exc:
        raise ValueError("install the handwriting extra to augment SVG paths") from exc

    bank = load_glyphs(source, extra)
    digest = hashlib.sha256()
    for path in (source, *extra):
        digest.update(hashlib.sha256(Path(path).read_bytes()).digest())
    rng = random.Random(seed)
    compressed = io.BytesIO()
    size = count = skipped = 0
    with gzip.GzipFile(filename="", fileobj=compressed, mode="wb", mtime=0) as stream:
        def write(value):
            nonlocal size
            data = value.encode("utf-8")
            size += len(data)
            if size > MAX_SVGZ_EXPANDED_BYTES:
                raise ValueError("synthetic SVG exceeds the decompressed size limit; use fewer variants")
            stream.write(data)

        write(f'<svg xmlns="http://www.w3.org/2000/svg" data-origin="synthetic" '
              f'data-source-sha256="{digest.hexdigest()}" data-seed="{seed}"><defs>')
        for key, options in bank.items():
            phrase = " " in key
            for paths, advance, baseline in options:
                recorded = []
                for d in paths:
                    pen = RecordingPen()
                    parse_path(d, pen)
                    recorded.append(pen.value)
                for _ in range(variants):
                    shapes, width = _variant(recorded, advance, baseline, rng, phrase)
                    width = round(width, 2)
                    if (not 1 <= width <= (1200 if phrase else 400)
                            or any(len(d) > (300_000 if phrase else 100_000) for d in shapes)):
                        skipped += 1
                        continue
                    marker = ' data-phrase="true"' if phrase else ""
                    write(f'<symbol data-text="{html.escape(key, quote=True)}"{marker} '
                          f'data-origin="synthetic" data-advance="{width}" '
                          f'data-baseline="{baseline}">')
                    for d in shapes:
                        write(f'<path d="{d}"/>')
                    write("</symbol>")
                    count += 1
        write("</defs></svg>")
    if not count:
        raise ValueError("no synthetic variants could be generated")
    data = compressed.getvalue()
    if len(data) > MAX_BANK_BYTES:
        raise ValueError("compressed synthetic bank exceeds the file size limit")
    with destination.open("xb") as stream:
        stream.write(data)
    return dict(variants=count, skipped=skipped, uncompressed_bytes=size,
                compressed_bytes=len(data), seed=seed, output=str(destination.resolve()))
