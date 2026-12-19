"""Generate shifted phrase outlines for the text of a local document."""

import gzip
import hashlib
import html
import io
import math
import random
import re
from collections import Counter
from pathlib import Path

from .documents import parse_document
from .handwriting import MAX_BANK_BYTES, MAX_SVGZ_EXPANDED_BYTES, _mul, coverage, layout, load_ink_bank
from .ink_augment import _format
from .ink_pairs import add_pairs
from .ink_style import read_style


def _phrases(document):
    values = [document["title"]]
    for block in document["blocks"]:
        if "text" in block:
            values.append(block["text"])
        elif "heading" in block:
            values.append(block["heading"])
        elif "paragraph" in block:
            values.extend(part["text"] for part in block["paragraph"] if "text" in part)
    result = Counter()
    for value in values:
        for match in re.finditer(r"[^\W\d_]+(?: [^\W\d_]+)+", value):
            words = match.group().split(" ")
            for size in (2, 3):
                for i in range(len(words)-size+1):
                    phrase = " ".join(words[i:i+size])
                    if len(phrase) <= 32:
                        result[phrase] += 1
    return result


def generate_phrases(source, document, output, variants=1, seed=0, extra=(), pairs=(), limit=40):
    """Render new phrases from a document into a reusable compressed SVG bank."""
    if not 1 <= variants <= 3 or not 1 <= limit <= 100:
        raise ValueError("use 1..3 variants and a limit of 1..100")
    destination = Path(output)
    if destination.suffix.lower() != ".svgz":
        raise ValueError("phrase output must use .svgz")
    if destination.exists():
        raise FileExistsError(destination)
    try:
        from fontTools.pens.boundsPen import BoundsPen
        from fontTools.pens.svgPathPen import SVGPathPen
        from fontTools.pens.transformPen import TransformPen
        from fontTools.svgLib.path import parse_path
    except ImportError as exc:
        raise ValueError("install the handwriting extra to generate phrases") from exc

    bank = load_ink_bank(source, None, extra)
    added = add_pairs(bank, pairs)
    style = read_style(source)
    style["fragment_keys"].update(added)
    doc = parse_document(document)
    candidates = _phrases(doc)
    rng = random.Random(seed)
    digest = hashlib.sha256()
    for path in (source, document, *extra, *pairs):
        digest.update(hashlib.sha256(Path(path).read_bytes()).digest())
    data = io.BytesIO()
    size = count = skipped = 0
    with gzip.GzipFile(filename="", fileobj=data, mode="wb", mtime=0) as stream:
        def write(value):
            nonlocal size
            encoded = value.encode("utf-8")
            size += len(encoded)
            if size > MAX_SVGZ_EXPANDED_BYTES:
                raise ValueError("phrase bank exceeds size limit; reduce the limit or variants")
            stream.write(encoded)

        write(f'<svg xmlns="http://www.w3.org/2000/svg" data-origin="synthetic-phrase" '
              f'data-source-sha256="{digest.hexdigest()}" data-seed="{seed}"><defs>')
        for phrase, _ in candidates.most_common():
            if phrase in bank:
                continue
            if count >= limit*variants:
                break
            snippet = {"title": phrase, "blocks": []}
            if coverage(snippet, bank)["missing_text"]:
                skipped += 1
                continue
            for _ in range(variants):
                pages = layout(snippet, bank, seed=rng.randrange(2**30), size=28, style=style)
                if len(pages) != 1:
                    skipped += 1
                    continue
                scale = 100/(28*1.13)
                normalize = (scale, 0, 0, scale, 4-31*scale, 75-44*scale)
                pen = SVGPathPen(None, ntos=_format)
                bounds = BoundsPen(None)
                for d, matrix, *_ in pages[0]:
                    transform = _mul(normalize, matrix)
                    parse_path(d, TransformPen(pen, transform))
                    parse_path(d, TransformPen(bounds, transform))
                shape = pen.getCommands()
                if not bounds.bounds or len(shape) > 300_000:
                    skipped += 1
                    continue
                advance = math.ceil(bounds.bounds[2]+4)
                if not 1 <= advance <= 1200:
                    skipped += 1
                    continue
                write(f'<symbol data-text="{html.escape(phrase, quote=True)}" data-phrase="true" '
                      f'data-origin="synthetic-phrase" data-advance="{advance}" data-baseline="75">'
                      f'<path d="{shape}"/></symbol>')
                count += 1
        write("</defs></svg>")
    if not count:
        raise ValueError("no new phrases could be generated from the document")
    compressed = data.getvalue()
    if len(compressed) > MAX_BANK_BYTES:
        raise ValueError("compressed phrase bank exceeds file size limit")
    with destination.open("xb") as stream:
        stream.write(compressed)
    return dict(variants=count, skipped=skipped, uncompressed_bytes=size,
                compressed_bytes=len(compressed), seed=seed, output=str(destination.resolve()))
