"""Build joined and separate letter pairs from local handwriting outlines."""

import gzip
import hashlib
import html
import io
import random
from pathlib import Path

from .handwriting import MAX_BANK_BYTES, MAX_SVGZ_EXPANDED_BYTES, load_glyphs


def _translated(path, x, y):
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.svgLib.path import parse_path

    pen = SVGPathPen(None)
    parse_path(path, TransformPen(pen, (1, 0, 0, 1, x, y)))
    return pen.getCommands()


def make_pairs(source, output, variants=1, seed=0, extra=()):
    import xml.etree.ElementTree as ET

    from .ink_connections import ConnectionModel
    from .ink_style import join, read_style, stroke_contact

    style = None
    if Path(source).suffix.lower() == ".svg" and ET.parse(source).getroot().get("data-style"):
        style = read_style(source)
    model = ConnectionModel(style)
    if not 1 <= variants <= 3:
        raise ValueError("pair variants must be between 1 and 3")
    destination = Path(output)
    if destination.suffix.lower() != ".svgz":
        raise ValueError("pair output must use .svgz")
    if destination.exists():
        raise FileExistsError(destination)
    bank = load_glyphs(source, extra)
    letters = sorted(k for k in bank if len(k) == 1 and ("а" <= k <= "я" or k == "ё"))
    if len(letters) < 2:
        raise ValueError("at least two lowercase Cyrillic letters are required")
    rng = random.Random(seed)
    digest = hashlib.sha256()
    for path in (source, *extra):
        digest.update(hashlib.sha256(Path(path).read_bytes()).digest())
    data = io.BytesIO()
    size = count = skipped = connected = 0
    with gzip.GzipFile(filename="", fileobj=data, mode="wb", mtime=0) as stream:
        def write(value):
            nonlocal size
            encoded = value.encode("utf-8")
            size += len(encoded)
            if size > MAX_SVGZ_EXPANDED_BYTES:
                raise ValueError("pair bank exceeds size limit; use fewer variants")
            stream.write(encoded)

        write(f'<svg xmlns="http://www.w3.org/2000/svg" data-origin="synthetic-pair" '
              f'data-source-sha256="{digest.hexdigest()}" data-seed="{seed}"><defs>')
        for first in letters:
            for second in letters:
                for _ in range(variants):
                    p1, a1, b1 = rng.choice(bank[first])
                    p2, a2, b2 = rng.choice(bank[second])
                    y1, y2 = 75-b1, 75-b2
                    tail = stroke_contact(p1, (1, 0, 0, 1, 0, y1), 1)
                    head = stroke_contact(p2, (1, 0, 0, 1, 0, y2), 0)
                    if not tail or not head:
                        skipped += 1
                        continue
                    bridge = None
                    if rng.random() < model.probability(first+second):
                        shift_x = tail[0]+rng.uniform(3.2, 6.0)-head[0]
                        shift_y = max(-4, min(4, tail[1]-head[1]+rng.uniform(-1.1, 1.1)))
                        end = (head[0]+shift_x, head[1]+shift_y, head[2])
                        bridge = join(tail, end, 100, rng)
                    if not bridge:
                        shift_x, shift_y = a1+rng.uniform(-.6, 2), rng.uniform(-1, 1)
                    advance = max(a1, shift_x+a2)
                    if not 1 <= advance <= 400:
                        skipped += 1
                        continue
                    paths = [_translated(p, 0, y1) for p in p1]
                    paths += [_translated(p, shift_x, y2+shift_y) for p in p2]
                    if bridge:
                        bridge_path, transform = bridge
                        paths.append(_translated(bridge_path, transform[4], transform[5]))
                    if any(len(p) > 100_000 for p in paths):
                        skipped += 1
                        continue
                    write(f'<symbol data-text="{html.escape(first+second, quote=True)}" '
                          f'data-origin="synthetic-pair" data-connection="{"joined" if bridge else "separate"}" '
                          f'data-advance="{advance:.2f}" data-baseline="75">')
                    for path in paths:
                        write(f'<path d="{path}"/>')
                    write("</symbol>")
                    count += 1
                    connected += bool(bridge)
        write("</defs></svg>")
    if not count:
        raise ValueError("no letter pairs could be generated")
    compressed = data.getvalue()
    if len(compressed) > MAX_BANK_BYTES:
        raise ValueError("compressed pair bank exceeds file size limit")
    with destination.open("xb") as stream:
        stream.write(compressed)
    return dict(pairs=count, joined=connected, separate=count-connected, skipped=skipped,
                letters=len(letters), uncompressed_bytes=size,
                compressed_bytes=len(compressed), seed=seed, output=str(destination.resolve()))


def add_pairs(bank, paths):
    """Add generated pairs only where an observed pair is unavailable."""
    added = set()
    for path in paths:
        for key, options in load_glyphs(path).items():
            if len(key) != 2 or not key.isalpha():
                raise ValueError("pair banks must contain only two-letter symbols")
            if key not in bank:
                bank[key] = options
                added.add(key)
    return added
