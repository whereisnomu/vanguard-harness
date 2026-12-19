"""Lay out a document using digitized SVG glyphs and local vector math."""

import html
import io
import math
import random
import re
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

from .documents import parse_document

PAGE_W, PAGE_H = 595.28, 841.89
MARGIN = 56
SVG_NS = "{http://www.w3.org/2000/svg}"
IDENTITY = (1, 0, 0, 1, 0, 0)


def _mul(a, b):
    """Compose two SVG affine transforms."""
    aa, ab, ac, ad, ae, af = a
    ba, bb, bc, bd, be, bf = b
    return (aa * ba + ac * bb, ab * ba + ad * bb, aa * bc + ac * bd,
            ab * bc + ad * bd, aa * be + ac * bf + ae, ab * be + ad * bf + af)


def _translate(x, y):
    return (1, 0, 0, 1, x, y)


def _number(value, label, low, high):
    try:
        n = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid {label}") from exc
    if not math.isfinite(n) or not low <= n <= high:
        raise ValueError(f"{label} must be between {low} and {high}")
    return n


def load_glyphs(path, extra=()):
    """Read an SVG sprite containing symbols with filled paths in a common coordinate system."""
    path = Path(path)
    if path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("glyph SVG exceeds 8 MiB")
    root = ET.fromstring(path.read_text(encoding="utf-8-sig"))
    if root.tag != SVG_NS + "svg":
        raise ValueError("glyph bank must be an SVG")
    bank = {}
    for symbol in root.iter(SVG_NS + "symbol"):
        text = symbol.get("data-text", "")
        if not text or len(text) > 16 or any(c.isspace() for c in text):
            raise ValueError("each symbol needs data-text with 1..16 nonspace characters")
        if symbol.get("viewBox", "0 0 100 100") != "0 0 100 100":
            raise ValueError("symbol viewBox must be 0 0 100 100")
        if symbol.get("transform"):
            raise ValueError("symbol transforms must be applied to path coordinates first")
        advance = _number(symbol.get("data-advance", 60), "advance", 1, 400)
        baseline = _number(symbol.get("data-baseline", 75), "baseline", 0, 100)
        paths = []
        for child in symbol:
            if child.tag != SVG_NS + "path" or set(child.attrib) - {"d", "fill", "fill-rule"}:
                raise ValueError("symbols must contain plain filled paths without transforms")
            d = child.get("d", "")
            if not d or len(d) > 100_000:
                raise ValueError("invalid glyph path")
            if child.get("fill-rule", "nonzero") != "nonzero":
                raise ValueError("paths must use the nonzero fill rule")
            paths.append(d)
        if not paths:
            raise ValueError("each symbol must contain at least one path")
        bank.setdefault(text, []).append((paths, advance, baseline))
    if not bank:
        raise ValueError("glyph bank has no symbols")
    for other in extra:
        for key, variants in load_glyphs(other).items():
            bank.setdefault(key, []).extend(variants)
    return bank


def _math_path(formula, size):
    try:
        from matplotlib.font_manager import FontProperties
        from matplotlib.path import Path as MathPath
        from matplotlib.textpath import TextPath
    except ImportError as exc:
        raise ValueError("install the handwriting extra to render SVG handwriting") from exc
    try:
        shape = TextPath((0, 0), "$" + formula + "$", size=size,
                         prop=FontProperties(family="DejaVu Sans"), usetex=False)
        box = shape.get_extents()
        if not all(math.isfinite(v) for v in (box.x0, box.x1, box.y0, box.y1)):
            raise ValueError("empty math expression")
        pieces = []
        for values, code in shape.iter_segments(curves=True, simplify=False):
            coords = [f"{float(v) * (1 if i % 2 == 0 else -1):.4f}"
                      for i, v in enumerate(values)]
            op = {MathPath.MOVETO: "M", MathPath.LINETO: "L", MathPath.CURVE3: "Q",
                  MathPath.CURVE4: "C", MathPath.CLOSEPOLY: "Z"}.get(code)
            if op:
                pieces.append(op + (" ".join(coords) if op != "Z" else ""))
        return " ".join(pieces), box.x0, box.x1 - box.x0, max(0, box.y1), max(0, -box.y0)
    except (ValueError, RuntimeError) as exc:
        raise ValueError(f"formula is not supported by Matplotlib mathtext: {formula}") from exc


@lru_cache(maxsize=4096)
def _warp_path(d, advance, variant):
    """Make small, repeatable changes to a glyph's control points."""
    if variant == 0:
        return d
    try:
        from fontTools.pens.recordingPen import RecordingPen
        from fontTools.pens.svgPathPen import SVGPathPen
        from fontTools.svgLib.path import parse_path
    except ImportError as exc:
        raise ValueError("install the handwriting extra to vary SVG paths") from exc
    recorded = RecordingPen()
    parse_path(d, recorded)
    output = SVGPathPen(None)
    bend_x, bend_y = ((0, 0), (0.9, -0.8), (-0.8, 0.7), (0.5, 1.0))[variant % 4]
    phase = variant * 2.39996
    for operation, points in recorded.value:
        adjusted = []
        for point in points:
            if point is None:
                adjusted.append(None)
            else:
                x, y = point
                dx = bend_x * math.sin(y * math.pi / 100)
                dy = bend_y * math.sin(x * math.pi / max(advance, 1))
                if variant >= 4:
                    # Smooth changes over a few letters preserve loops and shared endpoints.
                    dx += 1.45 * math.sin(x/17 + phase) * math.cos((y-60)/26)
                    dy += 1.25 * math.sin(x/23 - phase) * math.sin(y/30)
                adjusted.append((x + dx, y + dy))
        getattr(output, operation)(*adjusted)
    return output.getCommands()


@lru_cache(maxsize=256)
def _math_symbols(value, size):
    from matplotlib.font_manager import FontProperties
    from matplotlib.mathtext import MathTextParser

    shape = MathTextParser("path").parse("$" + value + "$", prop=FontProperties(size=size))
    symbols = [(chr(g[2]).replace("−", "-"), g[1], *g[-2:]) for g in shape.glyphs]
    return shape, symbols


def _equals(em, x, y, rng):
    """Keep the two bars separate at small sizes, with a shared pen angle."""
    tilt = rng.uniform(-.054, .05)
    gap = rng.uniform(.18, .23)
    for level in (-.5, .5):
        length = rng.uniform(.58, .69)
        weight = rng.uniform(.036, .052)
        bow = rng.uniform(-.026, .026)
        stroke = (f"M0 0 Q{length/2} {bow} {length} 0 l0 {weight*.78} "
                  f"Q{length/2} {bow+weight*1.25} 0 {weight}Z")
        yield stroke, (em, (tilt+rng.uniform(-.018,.018))*em, 0, em,
                       x+em*rng.uniform(.05,.11), -y+em*(level*gap-.29))


def _ink_math(value, size, bank, rng, pick=None):
    """Keep MathText positions and fraction rules when every symbol has an ink sample."""
    shape, symbols = _math_symbols(value, size)
    if not symbols or any(key not in bank for key, *_ in symbols):
        return None
    paths = []
    for key, em, x, y in symbols:
        if pick and key == "=":
            paths.extend(_equals(em, x, y, rng))
            continue
        strokes, advance, _ = pick(key, bank[key]) if pick else rng.choice(bank[key])
        variant = rng.randrange(32 if pick else 4)
        height = {"-": .085, "=": .31, "+": .59, "x": .55, "z": .53, "y": .72,
                  "(": .93, ")": .93, ".": .1, ",": .18}.get(key, .73)
        bottom = {"-": -.27, "=": -.16, "+": -.02, "y": .18, "(": .15, ")": .15}.get(key, 0)
        width = .77 if key in "+-=" else .37 if key in "()" else .57
        # Fit the actual outline, including samples with a different baseline or descent.
        from fontTools.pens.boundsPen import BoundsPen
        from fontTools.svgLib.path import parse_path
        bounds = BoundsPen(None)
        for stroke in strokes:
            parse_path(stroke, bounds)
        left, top, right, base = bounds.bounds
        sy = em * height / max(base - top, 1) * rng.uniform(.97, 1.03)
        sx = min(sy * 1.25, em * width / max(right - left, 1))
        tx = x + (em * width - (right + left) * sx) / 2
        ty = -y + em * bottom - base * sy
        matrix = (sx, 0, 0, sy, tx, ty)
        if pick:
            cx, cy = x + em*width/2, -y - em*.28
            tilt = rng.uniform(-.052, .052)
            stretch = rng.uniform(.93, 1.04)
            shift = rng.uniform(-.025,.025)*em
            change = (stretch, tilt, rng.uniform(-.055,.055), 1, 0, shift)
            matrix = _mul(_translate(cx, cy), _mul(change, _mul(_translate(-cx,-cy), matrix)))
        for stroke in strokes:
            paths.append((_warp_path(stroke, advance, variant), matrix))
    for x, y, w, h in shape.rects:
        paths.append((f"M0 0H{w}V{h}H0Z", _translate(x, -y-h)))
    return paths, shape.width, shape.height - shape.depth, shape.depth


def _segments(word, keys, fragments=()):
    # Prefer observed forms. Derived groups carry a small uncertainty penalty.
    cost = [0] * (len(word) + 1)
    chosen = [None] * len(word)
    for i in reversed(range(len(word))):
        cost[i] = 1 + cost[i+1]
        for key in keys:
            penalty = .6 if key in fragments else 0
            if word.startswith(key, i) and cost[i+len(key)] + penalty < cost[i]:
                chosen[i] = key
                cost[i] = cost[i+len(key)] + penalty
                if not cost[i]:
                    break
    i = 0
    while i < len(word):
        key = chosen[i] or word[i]
        yield key
        i += len(key)


def coverage(doc, bank):
    keys = sorted(bank, key=len, reverse=True)
    missing, math_missing = set(), set()
    formulas = 0
    for block in [{"text": doc["title"]}, *doc["blocks"]]:
        for part in block.get("paragraph", [block]):
            kind, value = next(iter(part.items()))
            if kind == "math":
                _, symbols = _math_symbols(value, 18)
                absent = {s[0] for s in symbols} - bank.keys()
                math_missing.update(absent)
                formulas += bool(absent)
            else:
                for word in value.split():
                    missing.update(k for k in _segments(word, keys) if k not in bank)
    return dict(samples=sum(map(len, bank.values())), distinct=len(bank), missing_text=sorted(missing),
                missing_math=sorted(math_missing), typeset_formulas=formulas)


def _supplement(bank, missing, font):
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.ttLib import TTFont

    with TTFont(font) as face:
        glyphs = face.getGlyphSet()
        cmap = face.getBestCmap()
        scale = 95 / face["head"].unitsPerEm
        for key in missing:
            if ord(key) not in cmap:
                raise ValueError(f"Fallback font lacks {key!r}")
            glyph = glyphs[cmap[ord(key)]]
            pen = SVGPathPen(glyphs)
            glyph.draw(TransformPen(pen, (scale, 0, 0, -scale, 0, 75)))
            bank[key] = [([pen.getCommands()], glyph.width * scale, 75)]


def layout(doc, bank, seed=0, size=18, text_bank=None, style=None):
    """Return pages of paths and transforms in top down PDF points."""
    size = _number(size, "size", 8, 36)
    rng = random.Random(seed)
    text_bank = text_bank or bank
    keys = sorted(text_bank, key=len, reverse=True)
    pages = [[]]
    x, y = MARGIN, MARGIN + size
    right, bottom = PAGE_W - MARGIN, PAGE_H - MARGIN
    line_height = size * 1.65
    line_used = False
    recent = {}

    def pick(key, options):
        index = rng.randrange(len(options))
        if len(options) > 1 and index == recent.get(key):
            index = (index + rng.randrange(1, len(options))) % len(options)
        recent[key] = index
        return options[index]
    slope = phase = 0
    if style:
        from .ink_style import join, stroke_contact
        x, y = 31, 44
        right, bottom = PAGE_W - 32, PAGE_H - 45
        line_height = size * 1.19
        slope = rng.choice(style["slopes"])
        phase = rng.random() * 6

    def drift(pos):
        if not style:
            return 0
        return (pos-31)*slope*.65 + size*.055*math.sin(phase + pos/(size*4))

    def room(height):
        nonlocal x, y, line_used
        if y + height > bottom:
            pages.append([])
            x, y, line_used = MARGIN, MARGIN + size, False
            if style:
                x, y = 31, 44

    def newline(height=None):
        nonlocal x, y, line_used, slope, phase
        x = MARGIN
        y += height if height is not None else line_height
        if style:
            x = rng.uniform(24, 38)
            slope = .28*slope + .72*rng.choice(style["slopes"])
            phase += rng.uniform(.7, 2.4)
            y += rng.uniform(-.11, .11)*size
        line_used = False

    def glyphs(word, scale):
        result = []
        prior_contact = None
        if style:
            scale *= rng.uniform(.94, 1.07)
            lean = rng.uniform(-.095, .03)
            offset = 0
        for key in _segments(word, keys, style.get("fragment_keys", ()) if style else ()):
            if key not in text_bank:
                raise ValueError(f"glyph bank has no entry for {key!r} in {word!r}")
            if style and prior_contact and key.islower() and not key.isascii():
                options = text_bank[key]
                scores = []
                for index, (candidate, pitch, base) in enumerate(options):
                    entry = stroke_contact(candidate, _translate(0, -base), 0)
                    if entry:
                        dx, dy = entry[0]-prior_contact[0], entry[1]-prior_contact[1]
                        cost = abs(dx-4) + .8*abs(dy) + 2*abs(entry[2]-prior_contact[2])
                        cost += 2*max(0, -dx)
                    else:
                        cost = 35
                    if index == recent.get(key) and len(options) > 1:
                        cost += 9
                    scores.append(math.exp(-min(cost, 120)/12))
                index = rng.choices(range(len(options)), weights=scores, k=1)[0]
                recent[key] = index
                paths, advance, baseline = options[index]
            else:
                paths, advance, baseline = pick(key, text_bank[key]) if style else rng.choice(text_bank[key])
            if style:
                end = stroke_contact(paths, _translate(0, -baseline), 1) if key.isalpha() else None
                prior_contact = (end[0]-advance, end[1], end[2]) if end else None
            group = style and len(key) > 1
            sx = scale / 100 * rng.uniform(.99 if group else .97, 1.01 if group else 1.03)
            sy = scale / 100 * rng.uniform(.99 if group else .95, 1.01 if group else 1.05)
            angle = math.radians(rng.uniform(-.45 if group else -1.3, .45 if group else 1.3))
            skew = math.tan(math.radians(rng.uniform(-2, 2)))
            if style:
                skew += lean
                if key.isalpha():
                    if len(key) == 1:
                        target = 36 * style["width"]
                        sx *= max(.94, min(1.06, target / advance))
                    sy *= 1.16
                if key in ("-", "+", "="):
                    baseline += 14
            rot = (math.cos(angle), math.sin(angle), -math.sin(angle), math.cos(angle), 0, 0)
            shear = (1, 0, skew, 1, 0, 0)
            transform = _mul(rot, _mul(shear, _mul((sx, 0, 0, sy, 0, 0),
                                                   _translate(0, -baseline))))
            variant = rng.randrange(4 if group else 32) if style else rng.randrange(4)
            varied = [_warp_path(d, advance, variant) for d in paths]
            if style:
                offset = offset*.65 + scale*rng.uniform(-.025,.025)
                result.append((varied, transform, (advance-1)*sx, offset, key))
            else:
                result.append((varied, transform, advance*sx, rng.uniform(-.7,.7), key))
        return result

    def place_word(word, scale, items=None):
        nonlocal x, line_used
        items = items if items is not None else glyphs(word, scale)
        width = sum(item[2] for item in items)
        if line_used and x + width > right:
            newline()
        previous = None
        for paths, transform, advance, jitter, key in items:
            if line_used and x + advance > right:
                newline()
            room(line_height * 0.3)
            matrix = _mul(_translate(x, y + jitter + drift(x)), transform)
            if style and key.isalpha() and not key.isascii():
                probability = 1 - style["breaks"]
                if previous:
                    pair = (previous[0] + key[0]).lower()
                    probability = .35*probability + .65*style["pairs"].get(pair, probability)
                connect = previous and line_used and key.islower() and rng.random() < min(.95, .36+.65*probability)
                if connect:
                    entry = stroke_contact(paths, matrix, 0)
                    exit_point = previous[1]
                    if entry and exit_point:
                        dx, dy = entry[0]-exit_point[0], entry[1]-exit_point[1]
                        # Move nearby forms slightly before drawing the connecting stroke.
                        if -scale*.10 < dx < scale*.42 and abs(dy) < scale*.25:
                            shift_x = max(-scale*.09, min(scale*.09, scale*.045-dx))
                            shift_y = max(-scale*.045, min(scale*.045, -dy*.35))
                            x += shift_x
                            matrix = _mul(_translate(shift_x, shift_y), matrix)
                            entry = stroke_contact(paths, matrix, 0)
                    bridge = join(exit_point, entry, scale, rng)
                    if bridge:
                        pages[-1].append(bridge)
                previous = (key[-1], stroke_contact(paths, matrix, 1))
            else:
                previous = None
            pages[-1].extend((d, matrix) for d in paths)
            x += advance
            line_used = True

    def text(value, scale):
        nonlocal x
        tokens = re.findall(r"\n|[^\S\n]+|[^\s]+", value)
        for i, token in enumerate(tokens):
            if token == "\n":
                newline()
            elif token.isspace():
                if line_used:
                    x += scale * (style["space"]*.31*rng.uniform(.78,1.22) if style else .32)
            else:
                items = glyphs(token, scale)
                if style and line_used and i+3 == len(tokens) and tokens[i+1].isspace() and '\n' not in tokens[i+1]:
                    last = tokens[i+2]
                    if not last.isspace():
                        last_width = sum(text_bank[k][0][1] for k in _segments(last, keys)
                                         if k in text_bank) * scale / 100
                        width = sum(item[2] for item in items) + scale*.45 + last_width
                        if x + width > right and width < (right-MARGIN)*.65:
                            newline()
                place_word(token, scale, items)

    def formula(value, scale, display):
        nonlocal x, y, line_used
        ink = _ink_math(value, scale, bank, rng, pick if style else None)
        if ink:
            shapes, width, ascent, descent = ink
        else:
            d, x0, width, ascent, descent = _math_path(value, scale)
            shapes = [(d, _translate(-x0, 0))]
        available = right - MARGIN
        factor = min(1, available / max(width + 4, 1))
        width, ascent, descent = width * factor, ascent * factor, descent * factor
        if display:
            if line_used:
                newline()
            room(ascent + descent + 8)
            y += max(0, ascent - size)
            px = MARGIN + (available - width) / 2
            if style:
                px = x + rng.uniform(0, 14)
        else:
            if line_used and x + width + 3 > right:
                newline()
            room(descent + 3)
            px = x
        matrix = (factor, 0, 0, factor, px, y)
        if style:
            matrix = (factor, slope*factor, 0, factor, px, y+drift(px))
        pages[-1].extend((d, _mul(matrix, transform)) for d, transform in shapes)
        if display:
            newline(max(line_height, descent + size + 8))
        else:
            x += width + 3
            line_used = True

    text(doc["title"], size * (1.13 if style else 1.3))
    newline(line_height * 1.4)
    for block in doc["blocks"]:
        kind, value = next(iter(block.items()))
        if kind == "math":
            formula(value, size * (1.04 if style else 1.1), True)
        elif kind == "paragraph":
            for part in value:
                if "text" in part:
                    text(part["text"], size)
                else:
                    formula(part["math"], size, False)
            newline(line_height * 1.25)
        else:
            text(value, size * (1.15 if kind == "heading" else 1))
            newline(line_height * 1.25)
    return pages


def _svg(page):
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="210mm" height="297mm" '
           f'viewBox="0 0 {PAGE_W} {PAGE_H}">', '<rect width="100%" height="100%" fill="white"/>']
    for d, matrix, *color in page:
        transform = " ".join(f"{n:.5f}" for n in matrix)
        ink = color[0] if color else "#162858"
        out.append(f'<path d="{html.escape(d, quote=True)}" transform="matrix({transform})" fill="{ink}"/>')
    return ("\n".join(out) + "\n</svg>\n").encode("utf-8")


def _pdf(pages):
    try:
        from fontTools.pens.recordingPen import RecordingPen
        from fontTools.svgLib.path import parse_path
        from reportlab.pdfgen import canvas
    except ImportError as exc:
        raise ValueError("install the handwriting extra to render PDF") from exc
    data = io.BytesIO()
    pdf = canvas.Canvas(data, pagesize=(PAGE_W, PAGE_H), pageCompression=1)
    cache = {}
    for page in pages:
        pdf.saveState()
        pdf.transform(1, 0, 0, -1, 0, PAGE_H)
        pdf.setFillColorRGB(22 / 255, 40 / 255, 88 / 255)
        for d, matrix, *color in page:
            if d not in cache:
                pen = RecordingPen()
                parse_path(d, pen)
                cache[d] = pen.value
            pdf.saveState()
            if color:
                pdf.setFillColor(color[0])
            pdf.transform(*matrix)
            path = pdf.beginPath()
            current = (0, 0)
            for op, args in cache[d]:
                if op == "moveTo":
                    path.moveTo(*args[0])
                    current = args[0]
                elif op == "lineTo":
                    path.lineTo(*args[0])
                    current = args[0]
                elif op == "curveTo":
                    path.curveTo(*args[0], *args[1], *args[2])
                    current = args[2]
                elif op == "qCurveTo":
                    control, end = args
                    p1 = tuple(current[i] + 2 / 3 * (control[i] - current[i]) for i in (0, 1))
                    p2 = tuple(end[i] + 2 / 3 * (control[i] - end[i]) for i in (0, 1))
                    path.curveTo(*p1, *p2, *end)
                    current = end
                elif op in ("closePath", "endPath"):
                    if op == "closePath":
                        path.close()
                else:
                    raise ValueError(f"unsupported SVG path operation: {op}")
            pdf.drawPath(path, stroke=0, fill=1, fillMode=1)
            pdf.restoreState()
        pdf.restoreState()
        pdf.showPage()
    pdf.save()
    return data.getvalue()


def generate_handwriting(input_path, glyph_path, output_stem, formats, seed=0, size=18, fallback=None,
                         extra=(), style=None, plot=None):
    if not formats or set(formats) - {"svg", "pdf"}:
        raise ValueError("formats must be svg or pdf")
    doc, bank = parse_document(input_path), load_glyphs(glyph_path, extra)
    if style:
        from .ink_style import read_style
        bank.update(load_glyphs(style))
        style = read_style(style)
    report = coverage(doc, bank)
    text_bank = bank.copy()
    if report["missing_text"]:
        if not fallback:
            raise ValueError(f"Missing text samples: {report['missing_text']}. Supply --fallback-font")
        _supplement(text_bank, report["missing_text"], fallback)
    pages = layout(doc, bank, seed, size, text_bank, style)
    if plot:
        from .ink_plot import graph
        pages.append(graph(*plot, bank=text_bank, style=style, seed=seed))
    stem = Path(output_stem).expanduser().resolve()
    if not stem.parent.is_dir():
        raise ValueError("output directory must already exist")
    outputs = {}
    if "svg" in formats:
        for i, page in enumerate(pages, 1):
            suffix = f"-{i:03d}" if len(pages) > 1 else ""
            outputs[Path(str(stem) + suffix + ".svg")] = _svg(page)
    if "pdf" in formats:
        outputs[Path(str(stem) + ".pdf")] = _pdf(pages)
    for path in outputs:
        if path.exists():
            raise FileExistsError(f"output already exists: {path}")
    created = []
    try:
        for path, content in outputs.items():
            with path.open("xb") as stream:
                created.append(path)
                stream.write(content)
    except Exception:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    return [str(path) for path in outputs]
