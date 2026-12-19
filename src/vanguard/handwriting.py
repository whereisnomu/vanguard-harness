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
MAX_BANK_BYTES = 16 * 1024 * 1024
MAX_SVGZ_EXPANDED_BYTES = 64 * 1024 * 1024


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
    if path.stat().st_size > MAX_BANK_BYTES:
        raise ValueError("glyph SVG exceeds 16 MiB")
    if path.suffix.lower() == ".svgz":
        import gzip

        with gzip.open(path, "rb") as stream:
            data = stream.read(MAX_SVGZ_EXPANDED_BYTES + 1)
        if len(data) > MAX_SVGZ_EXPANDED_BYTES:
            raise ValueError("decompressed glyph SVG exceeds 64 MiB")
        root = ET.fromstring(data.decode("utf-8-sig"))
    else:
        root = ET.fromstring(path.read_text(encoding="utf-8-sig"))
    if root.tag != SVG_NS + "svg":
        raise ValueError("glyph bank must be an SVG")
    bank = {}
    for symbol in root.iter(SVG_NS + "symbol"):
        text = symbol.get("data-text", "")
        phrase = symbol.get("data-phrase") == "true"
        if phrase and (len(text) > 48 or not 2 <= len(text.split(" ")) <= 3
                       or not all(word.isalpha() for word in text.split(" "))):
            raise ValueError("invalid phrase symbol")
        if not phrase and (not text or len(text) > 16 or any(c.isspace() for c in text)):
            raise ValueError("each symbol needs data-text with 1..16 nonspace characters")
        if symbol.get("viewBox", "0 0 100 100") != "0 0 100 100":
            raise ValueError("symbol viewBox must be 0 0 100 100")
        if symbol.get("transform"):
            raise ValueError("symbol transforms must be applied to path coordinates first")
        advance = _number(symbol.get("data-advance", 60), "advance", 1, 1200 if phrase else 400)
        baseline = _number(symbol.get("data-baseline", 75), "baseline", 0, 100)
        paths = []
        for child in symbol:
            if child.tag != SVG_NS + "path" or set(child.attrib) - {"d", "fill", "fill-rule"}:
                raise ValueError("symbols must contain plain filled paths without transforms")
            d = child.get("d", "")
            if not d or len(d) > (300_000 if phrase else 100_000):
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


def load_ink_bank(path, style=None, extra=()):
    """Combine the base, observed style and additional banks in that order."""
    bank = load_glyphs(path)
    if style:
        bank.update(load_glyphs(style))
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
    if not symbols or any(key not in bank and not (pick and key == "⋅") for key, *_ in symbols):
        return None
    paths = []
    for key, em, x, y in symbols:
        if pick and key == "⋅":
            # A centered multiplication dot stays handwritten even with a sparse bank.
            radius = em * rng.uniform(.040, .052)
            dot = (f"M{-radius:.3f} 0 Q{-radius:.3f} {-radius:.3f} 0 {-radius:.3f} "
                   f"Q{radius:.3f} {-radius:.3f} {radius:.3f} 0 "
                   f"Q{radius:.3f} {radius:.3f} 0 {radius:.3f} "
                   f"Q{-radius:.3f} {radius:.3f} {-radius:.3f} 0 Z")
            paths.append((dot, _translate(x + em*.14, -y - em*.26)))
            continue
        if pick and key == "=":
            paths.extend(_equals(em, x, y, rng))
            continue
        from .ink_math_forms import math_forms
        options = math_forms(key, bank[key])
        strokes, advance, _ = pick(key, options) if pick else rng.choice(options)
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


def _segments(word, keys, fragments=(), synthetic=(), preferred=()):
    # Prefer observed forms. Derived groups carry a small uncertainty penalty.
    cost = [0] * (len(word) + 1)
    chosen = [None] * len(word)
    for i in reversed(range(len(word))):
        cost[i] = 1 + cost[i+1]
        for key in keys:
            if key in synthetic and key not in preferred and (key in ("ля", "дж") or "у" in key) and all(c in keys for c in key):
                continue
            penalty = 0 if key in preferred else .9 if key in synthetic else .6 if key in fragments else 0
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
            if kind == "page_break":
                continue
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


def layout(doc, bank, seed=0, size=22, text_bank=None, style=None, pace_variation=.35, natural_ink=False,
           mood_map=None, direction_map=None, roundness=None, shape_map=None):
    """Return pages of paths and transforms in top down PDF points."""
    size = _number(size, "size", 8, 36)
    rng = random.Random(seed)
    from .ink_pace import MoodMap, PaceState
    pace = PaceState(_number(pace_variation, "writing variation", 0, 1), random.Random(seed ^ 0x51A7))
    if natural_ink and not style:
        raise ValueError("natural ink requires a personal style")
    if mood_map is not None and not natural_ink:
        raise ValueError("mood map requires natural ink")
    from .ink_shape import shape_outline, unit_value

    if (roundness is not None or shape_map is not None) and not natural_ink:
        raise ValueError("shape controls require natural ink")
    if roundness is not None:
        unit_value(roundness, "roundness")
    if roundness is not None and shape_map is not None:
        raise ValueError("roundness and shape map are mutually exclusive")
    mood_map = (mood_map or MoodMap.generated(seed)) if natural_ink else None
    from .ink_flow import InkFlow, pressure_outline, vary_outline
    flow = InkFlow(seed) if natural_ink else None

    def units(value):
        if isinstance(value, str):
            return len(re.findall(r"\S+", value))
        if isinstance(value, list):
            return sum(units(part) for part in value)
        if isinstance(value, dict):
            return sum(1 if key == "math" else units(part) for key, part in value.items()
                       if key in ("text", "heading", "math", "paragraph"))
        return 0

    total_units = max(1, units(doc["title"]) + units(doc["blocks"]))
    mood_cursor = 0
    current_direction = 0
    current_roundness = .5
    current_joins = None

    def advance_mood():
        nonlocal mood_cursor, current_direction, current_roundness, current_joins
        progress = (mood_cursor+.5)/total_units
        if flow:
            flow.set_mood(*mood_map.at(progress))
        if direction_map:
            current_direction = direction_map.at(progress)
        if flow:
            current_roundness = flow.care if roundness is None else roundness
            if shape_map:
                current_roundness, current_joins = shape_map.at(progress)
        if flow or direction_map:
            mood_cursor += 1
    text_bank = text_bank or bank
    if style:
        from .ink_proportions import readable_keys
        keys = sorted(readable_keys(text_bank), key=len, reverse=True)
    else:
        keys = sorted(text_bank, key=len, reverse=True)
    if natural_ink:
        # Shape individual letters when possible; retain whole forms as a fallback
        # for characters absent from the bank.
        keys = [key for key in keys if len(key) == 1 or not key.isalpha()
                or any(char not in text_bank for char in key)]
    pages = [[]]
    x, y = MARGIN, MARGIN + size
    right, bottom = PAGE_W - MARGIN, PAGE_H - MARGIN
    line_height = size * 1.65
    line_used = False
    recent = {}

    math_recent = {}
    math_stroke = 0

    def pick(key, options):
        nonlocal math_stroke
        from .ink_math_forms import math_te_forms, select_math_form
        if key in ("T", "Т"):
            options = math_te_forms(options)
        form = select_math_form(options, rng, math_recent.get(key))
        math_recent[key] = tuple(form[0])
        if flow:
            ink_phase, pressure = flow.pressure(math_stroke)
            math_stroke += 1
            return ([pressure_outline(d, ink_phase, pressure) for d in form[0]], *form[1:])
        return form
    slope = phase = 0
    if style:
        from .ink_connections import ConnectionModel
        from .ink_style import join, stroke_contact
        style = {**style, "connection_model": ConnectionModel(style)}
        x, y = 31, 44
        right, bottom = PAGE_W - 32, PAGE_H - 45
        line_height = size * 1.19
        forward = bool(style.get("forward_contacts"))
        guard = bool(style.get("bridge_guard"))
        slope = rng.choice(style["slopes"])
        phase = rng.random() * 6

    def drift(pos):
        if not style:
            return 0
        return ((pos-31)*slope*.65 + size*.055*math.sin(phase + pos/(size*4))
                + (flow.baseline(pos, size) + flow.tilt(pos) if flow else 0))

    def newpage():
        nonlocal x, y, line_used
        pages.append([])
        x, y, line_used = MARGIN, MARGIN + size, False
        if style:
            x, y = 31, 44
            pace.value = 0

    def room(height):
        if y + height > bottom:
            newpage()

    def newline(height=None):
        nonlocal x, y, line_used, slope, phase
        x = MARGIN
        y += height if height is not None else line_height
        if style:
            x = rng.uniform(24, 38)
            slope = .28*slope + .72*rng.choice(style["slopes"])
            phase += rng.uniform(.7, 2.4)
            pace.next_line()
            if flow:
                flow.next_line()
            y += rng.uniform(-.11, .11)*size
        line_used = False

    def glyphs(word, scale):
        from .ink_care import CareStyle

        result = []
        motion = flow.word() if flow else (1, 1, 0, 0)
        care_style = CareStyle(flow.care) if flow else None
        if style:
            pace_at_word = pace.at(x, phase)
            care = flow.care if flow else .5
            variation = .45 + 1.2*(1-care) if flow else 1+.55*(.5-care)
            scale *= (1+rng.uniform(-.06, .07)*variation) * (1 + .035*pace_at_word)
            lean = rng.uniform(-.095, .03) + .035*pace_at_word + motion[2]
            if flow:
                lean += .045*(.5-care)
            offset = 0
        segments = list(_segments(word, keys, style.get("fragment_keys", ()) if style else (),
                                  style.get("synthetic_pairs", ()) if style else (),
                                  style.get("specimen_starts", ()) if style else ()))
        if any(key not in text_bank for key in segments):
            missing = next(key for key in segments if key not in text_bank)
            raise ValueError(f"glyph bank has no entry for {missing!r} in {word!r}")
        if style:
            from .ink_selection import select_forms
            forms = (select_forms(segments, text_bank, style, recent, rng, care=flow.care) if flow
                     else select_forms(segments, text_bank, style, recent, rng))
        else:
            forms = [rng.choice(text_bank[key]) for key in segments]
        for index, (key, (paths, advance, baseline)) in enumerate(zip(segments, forms, strict=True)):
            group = style and len(key) > 1
            sx = scale / 100 * rng.uniform(.99 if group else .97, 1.01 if group else 1.03)
            sy = scale / 100 * rng.uniform(.99 if group else .95, 1.01 if group else 1.05)
            angle = math.radians(rng.uniform(-.45 if group else -1.3, .45 if group else 1.3))
            if care_style:
                jitter = .55 + 1.05*(1-care_style.care)
                sx = scale/100 + (sx-scale/100)*jitter
                sy = scale/100 + (sy-scale/100)*jitter
                angle *= jitter
            sx *= motion[0]
            sy *= motion[1]
            if care_style:
                # The same proportions and slant apply across the word, preserving joins.
                sx *= care_style.width
                sy *= care_style.height
            # SVG coordinates point down, so a rightward top needs a negative shear.
            skew = math.tan(math.radians(rng.uniform(-2, 2))) - math.tan(math.radians(current_direction))
            if style:
                skew += lean
                if care_style:
                    skew += care_style.lean
                if key.isalpha() or " " in key:
                    if len(key) == 1:
                        target = 36 * style["width"]
                        sx *= max(.94, min(1.06, target / advance))
                    if key == "у":
                        sx *= 1.04
                        sy *= 1.24
                    else:
                        sy *= 1.16
                if key in ("-", "+", "="):
                    baseline += 14
            rot = (math.cos(angle), math.sin(angle), -math.sin(angle), math.cos(angle), 0, 0)
            shear = (1, 0, skew, 1, 0, 0)
            transform = _mul(rot, _mul(shear, _mul((sx, 0, 0, sy, 0, 0),
                                                   _translate(0, -baseline))))
            variant = rng.randrange(4 if group else 32) if style else rng.randrange(4)
            if style and key == "у":
                from .ink_letters import extend_descender
                paths = [extend_descender(d, baseline) for d in paths]
            if flow:
                from .ink_care import care_outline

                paths = [shape_outline(d, round(current_roundness, 2), len(key) == 1 and key.isalpha())
                         for d in paths]
                paths = [care_outline(d, advance, baseline, round(flow.care, 2), round(flow.phase, 1))
                         for d in paths]
                ink_phase, pressure = flow.pressure(index)
                paths = [pressure_outline(d, ink_phase, pressure * (.8 if group else 1))
                         for d in paths]
            varied = [_warp_path(d, advance, variant) for d in paths]
            if flow:
                ink_phase = round(flow.phase, 1)
                amount = care_style.outline * (.65 if group else 1)
                varied = [vary_outline(d, advance, baseline, ink_phase, amount)
                          for d in varied]
            if style:
                offset = offset*.65 + scale*rng.uniform(-.045 if flow else -.025, .045 if flow else .025)
                result.append((varied, transform, (advance-1)*sx, offset+motion[3], key))
            else:
                result.append((varied, transform, advance*sx, rng.uniform(-.7,.7), key))
        return result

    def place_word(word, scale, items=None):
        nonlocal x, line_used
        items = items if items is not None else glyphs(word, scale)
        if style:
            from .ink_proportions import correct_word, readable_word
            if style.get("letter_widths"):
                items = correct_word(items, word, scale, style["letter_widths"])
            items = readable_word(items, word, scale)
        width = sum(item[2] for item in items)
        if line_used and x + width > right:
            newline()
        offsets = [(0, 0)] * len(items)
        connections = [False] * max(0, len(items)-1)
        if style and items:
            from .ink_spacing import position_offsets
            contacts = []
            cursor = 0
            for paths, transform, advance, jitter, key in items:
                matrix = _mul(_translate(cursor, jitter + drift(x+cursor)), transform)
                if key.isalpha() and not key.isascii():
                    contacts.append((stroke_contact(paths, matrix, 0, forward),
                                     stroke_contact(paths, matrix, 1, forward)))
                else:
                    contacts.append((None, None))
                cursor += advance
            for i in range(len(connections)):
                previous_key, key = items[i][4], items[i+1][4]
                if previous_key.isalpha() and not previous_key.isascii() and key.islower() and not key.isascii():
                    pair = (previous_key[-1] + key[0]).lower()
                    probability = style["connection_model"].probability(pair)
                    if pair in ("ля", "аз"):
                        probability = 1
                    if "join_probability" in style:
                        probability = style["join_probability"]
                    if current_joins is not None:
                        probability = current_joins
                    connections[i] = rng.random() < probability
            pairs = [(items[i][4][-1] + items[i+1][4][0]).lower() for i in range(len(connections))]
            offsets = position_offsets(contacts, connections, scale, pairs)
        previous = None
        previous_shape = None
        for i, (paths, transform, advance, jitter, key) in enumerate(items):
            if line_used and x + advance > right:
                newline()
                previous = None
                previous_shape = None
            room(line_height * 0.3)
            shift_x, shift_y = offsets[i]
            matrix = _mul(_translate(x + shift_x, y + jitter + drift(x) + shift_y), transform)
            if style and key.isalpha() and not key.isascii():
                if previous and line_used and i and connections[i-1]:
                    entry = stroke_contact(paths, matrix, 0, forward)
                    pair = (items[i-1][4][-1] + key[0]).lower()
                    blocked = None
                    if guard and previous_shape:
                        from .ink_geometry import bridge_blocked
                        def blocked(a, b, p=previous_shape):
                            return bridge_blocked(a, b, (p, (paths, matrix)))
                    bridge = join(previous, entry, scale, rng,
                                  max_gap=.16 if pair in ("ля", "аз") else .20, blocked=blocked)
                    if not bridge and previous_shape:
                        from .ink_contacts import short_contacts
                        contacts = short_contacts(previous_shape, (paths, matrix), scale)
                        if contacts:
                            from .ink_geometry import bridge_blocked
                            def fallback_blocked(a, b):
                                return bridge_blocked(a, b, (previous_shape, (paths, matrix)))
                            bridge = join(*contacts, scale, rng,
                                          max_gap=.16 if pair in ("ля", "аз") else .20,
                                          blocked=blocked or fallback_blocked)
                    if bridge:
                        pages[-1].append(bridge)
                previous = stroke_contact(paths, matrix, 1, forward)
                previous_shape = (paths, matrix)
            else:
                previous = None
                previous_shape = None
            if flow:
                pages[-1].extend((d, matrix, flow.tone(i)) for d in paths)
            else:
                pages[-1].extend((d, matrix) for d in paths)
            x += advance
            line_used = True

    def text(value, scale):
        nonlocal x
        tokens = re.findall(r"\n|[^\S\n]+|[^\s]+", value)
        i = 0
        while i < len(tokens):
            token = tokens[i]
            if token == "\n":
                newline()
            elif token.isspace():
                if line_used:
                    spacing = style["space"]*.31*rng.uniform(.78,1.22) if style else .32
                    x += scale * spacing * (1+.10*(flow.care-.5) if flow else 1)
            else:
                advance_mood()
                used_phrase = False
                # Whole-phrase crops hide individual word heights from the size guard.
                if style and not flow and not direction_map:
                    for count in (3, 2):
                        end = i+2*(count-1)
                        if end >= len(tokens) or any(tokens[j] != " " for j in range(i+1, end, 2)):
                            continue
                        last = re.fullmatch(r"([^\W\d_]+)([^\w\s]*)", tokens[end])
                        if not last:
                            continue
                        phrase = " ".join([*tokens[i:end:2], last[1]])
                        if phrase not in text_bank:
                            continue
                        items = glyphs(phrase, scale)
                        if sum(item[2] for item in items) > right-31:
                            continue
                        place_word(phrase, scale, items)
                        if last[2]:
                            place_word(last[2], scale)
                        i = end+1
                        used_phrase = True
                        break
                if used_phrase:
                    continue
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
            i += 1

    def formula(value, scale, display):
        nonlocal x, y, line_used
        advance_mood()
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
        if flow:
            pages[-1].extend((d, _mul(matrix, transform), flow.tone(i))
                             for i, (d, transform) in enumerate(shapes))
        else:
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
        if kind == "page_break":
            newpage()
        elif kind == "math":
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


def generate_handwriting(input_path, glyph_path, output_stem, formats, seed=0, size=22, fallback=None,
                         extra=(), style=None, plot=None, dpi=144, pair_banks=(), reference_banks=(), carnot=None,
                         letter_banks=(), pace_variation=.35, careful_joins=False, specimen_banks=(), natural_ink=False,
                         scan_texture=False, ink_report=False, mood_map=None, care_level=None, slant_map=None,
                         roundness=None, shape_map=None, stroke_bank=None, letterform=None):
    from .ink_pace import MoodMap

    if care_level is not None and mood_map is not None:
        raise ValueError("--care-level and --mood-map are mutually exclusive")
    if care_level is not None and not natural_ink:
        raise ValueError("--care-level requires --natural-ink")
    if (roundness is not None or shape_map) and not natural_ink:
        raise ValueError("shape controls require --natural-ink")
    if roundness is not None and shape_map:
        raise ValueError("--roundness and --shape-map are mutually exclusive")
    if letterform and not stroke_bank:
        raise ValueError("--letterform requires --stroke-bank")
    if roundness is not None:
        from .ink_care import CareStyle

        roundness = CareStyle.from_percent(roundness).care
    fixed_mood = MoodMap.constant_care(care_level) if care_level is not None else None
    if careful_joins and not style:
        raise ValueError("--careful-joins requires --style")
    if mood_map and not natural_ink:
        raise ValueError("--mood-map requires --natural-ink")
    if not formats or set(formats) - {"svg", "pdf", "png"}:
        raise ValueError("formats must be svg, pdf or png")
    if scan_texture and not set(formats) & {"pdf", "png"}:
        raise ValueError("--scan-texture requires PDF or PNG output")
    doc, bank = parse_document(input_path), load_ink_bank(glyph_path, style, extra)
    stroke_starts = {}
    if stroke_bank:
        from .ink_strokes_bank import apply_stroke_bank

        if (letterform or "mixed") == "mixed":
            stroke_starts = {key: len(forms) for key, forms in bank.items()}
        apply_stroke_bank(bank, stroke_bank, letterform or "mixed")
    from .ink_pairs import add_pairs

    synthetic_pairs = add_pairs(bank, pair_banks)
    if reference_banks and not style:
        raise ValueError("reference letters require a personal style")
    if letter_banks and not style:
        raise ValueError("letter variants require a personal style")
    variant_starts = {}
    if letter_banks:
        from .ink_letters import add_letter_variants

        variant_starts = add_letter_variants(bank, letter_banks)
    specimen_starts = {}
    if specimen_banks:
        if not style:
            raise ValueError("specimen banks require a personal style")
        from .ink_specimens import add_specimens
        specimen_starts = add_specimens(bank, specimen_banks)
    reference_starts = {}
    if reference_banks:
        from .ink_reference import add_references

        reference_starts = add_references(bank, reference_banks)
    if style:
        from .ink_style import read_style
        style = read_style(style)
        style["synthetic_pairs"] = synthetic_pairs
        style["reference_starts"] = reference_starts
        style["variant_starts"] = variant_starts
        style["specimen_starts"] = specimen_starts
        style["stroke_starts"] = stroke_starts
        if stroke_bank and letterform in ("print", "cursive"):
            style["join_probability"] = .05 if letterform == "print" else .9
        if careful_joins:
            style.update(forward_contacts=True, bridge_guard=True)
    report = coverage(doc, bank)
    text_bank = bank.copy()
    if report["missing_text"]:
        if not fallback:
            raise ValueError(f"Missing text samples: {report['missing_text']}. Supply --fallback-font")
        _supplement(text_bank, report["missing_text"], fallback)
    mood = (fixed_mood or (MoodMap.read(mood_map) if mood_map else MoodMap.generated(seed))) if natural_ink else None
    from .ink_direction import DirectionMap

    direction = DirectionMap.read(slant_map) if slant_map else None
    options = {"natural_ink": True, "mood_map": mood} if natural_ink else {}
    if direction:
        options["direction_map"] = direction
    if roundness is not None:
        options["roundness"] = roundness
    if shape_map:
        from .ink_shape import ShapeMap

        shape_map = ShapeMap.read(shape_map)
        options["shape_map"] = shape_map
    pages = layout(doc, bank, seed, size, text_bank, style, pace_variation, **options)
    if plot:
        from .ink_plot import graph
        pages.append(graph(*plot, bank=text_bank, style=style, seed=seed, natural_ink=natural_ink))
    if carnot:
        from .ink_carnot import graph
        pages.append(graph(*carnot, bank=text_bank, style=style, seed=seed, natural_ink=natural_ink))
    stem = Path(output_stem).expanduser().resolve()
    if not stem.parent.is_dir():
        raise ValueError("output directory must already exist")
    outputs = {}
    if "svg" in formats:
        for i, page in enumerate(pages, 1):
            suffix = f"-{i:03d}" if len(pages) > 1 else ""
            outputs[Path(str(stem) + suffix + ".svg")] = _svg(page)
    rasters = []
    png_data = []
    if scan_texture or ink_report:
        from PIL import Image
        from .ink_png import render_page
        from .ink_scan import scan_texture as apply_scan_texture

        for i, page in enumerate(pages):
            data = render_page(page, dpi)
            with Image.open(io.BytesIO(data)) as source:
                raster = apply_scan_texture(source, seed + i) if scan_texture else source.convert("RGB")
            rasters.append(raster)
            buffer = io.BytesIO()
            raster.save(buffer, format="PNG", dpi=(dpi, dpi))
            png_data.append(buffer.getvalue())
    if "pdf" in formats:
        if scan_texture:
            from .ink_scan import scan_pdf

            outputs[Path(str(stem) + ".pdf")] = scan_pdf(rasters)
        else:
            outputs[Path(str(stem) + ".pdf")] = _pdf(pages)
    if "png" in formats:
        from .ink_png import render_page

        for i, page in enumerate(pages, 1):
            suffix = f"-{i:03d}" if len(pages) > 1 else ""
            outputs[Path(str(stem) + suffix + ".png")] = png_data[i-1] if png_data else render_page(page, dpi)
    if ink_report:
        import json
        from .ink_scan import ink_metrics

        report = dict(seed=seed, dpi=dpi, scan_texture=scan_texture, pages=[ink_metrics(r) for r in rasters])
        if direction:
            report["letter_slant_offsets"] = direction.as_dict()
        if shape_map:
            report["letter_shape_timeline"] = shape_map.as_dict()
        if roundness is not None:
            report["letter_roundness"] = roundness
        if stroke_bank:
            report["letterform"] = letterform or "mixed"
        if mood:
            report["writing_mood"] = mood.as_dict()
            outputs[Path(str(stem) + "-mood-map.json")] = json.dumps(
                mood.as_dict(), ensure_ascii=False, indent=2).encode("utf-8")
            outputs[Path(str(stem) + "-mood-map.svg")] = mood.svg().encode("utf-8")
        outputs[Path(str(stem) + "-ink-report.json")] = json.dumps(report, indent=2).encode("utf-8")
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
