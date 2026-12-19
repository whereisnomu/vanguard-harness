"""Handwritten coordinate plots with exact mathematical anchors."""
import math
import random

from .handwriting import IDENTITY, _mul, _translate
from .ink_strokes import axis_position, bowed_line, handwritten_ink, pen_stroke, surface_ink


def graph(m, b, n, c, *, bank=None, style=None, seed=0, natural_ink=False):
    if not all(math.isfinite(v) and abs(v) <= 10000 for v in (m, b, n, c)) or m == n:
        raise ValueError("Plot requires bounded coefficients and a unique intersection")
    x = (c-b)/(m-n)
    y = m*x+b
    if not math.isfinite(y) or max(abs(x), abs(y)) > 10000:
        raise ValueError("Intersection lies outside the supported plotting range")
    rng = random.Random(seed)
    page = []
    ink, guide = "#162858", "#354a76"

    def stroke(points, width=1.35, color=ink, pressure=None, sampled=False):
        length = sum(math.dist(a, b) for a, b in zip(points, points[1:]))
        if natural_ink and color == ink and length > 12 and pressure is None:
            page.extend((d, IDENTITY, shade) for d, shade in
                        handwritten_ink(points, width*1.12, rng, expressive=True))
            return
        page.append((pen_stroke(points, width, rng, pressure, sampled), IDENTITY, color))

    def line(a, z, width=1.35, color=ink, anchors=(), roughness=.65):
        length = math.dist(a, z)
        if length > .01:
            profiles = style.get("pen_lines", []) if style else []
            profile = rng.choice(profiles) if profiles and length > 80 else None
            detail = profile.get("detail") if profile else None
            trace = detail or profile
            points = bowed_line(a, z, rng, anchors, roughness, trace["offsets"] if trace else None,
                                width if detail else None)
            if color == ink and length > 80:
                if natural_ink:
                    paths = handwritten_ink(points, width*1.12, rng, detail, expressive=True)
                else:
                    paths = surface_ink(points, width, rng, detail, ink, "#344571")
                page.extend((d, IDENTITY, shade) for d, shade in paths)
            else:
                stroke(points, width, color, trace["widths"] if trace else None, bool(detail))
            return points

    def label(value, px, py, size=17, align=0, prose=False):
        # Small changes keep ticks readable while avoiding typeset alignment.
        if not prose:
            size *= rng.uniform(.92, 1.10)
            px += rng.uniform(-1.5, 1.5)
            py += rng.uniform(-1.8, 1.8)
        if not prose and (value in ("x", "y", "p", "V") or
                          value and all(c in "0123456789-." for c in value) or
                          value.startswith("A(") and all(c in "A()0123456789-+.;e" for c in value)):
            # Use clear pen trajectories for the small axis labels and tick numbers.
            def varied_stroke(points, width):
                shear = rng.uniform(-.035, .035)
                stretch = rng.uniform(.98, 1.02)
                stroke([(x+shear*(y-py), py+stretch*(y-py)) for x, y in points], width)
            _fallback_label(value, px, py, size, align, varied_stroke)
            return
        # Reuse the same writer's forms as the text and equations on the other pages.
        from .handwriting import _ink_math, layout
        shapes = None
        if bank and prose:
            try:
                raw = layout({"title": value, "blocks": []}, bank, rng.randrange(2**30),
                             min(30, size), style=style, natural_ink=natural_ink)[0]
                from fontTools.pens.boundsPen import BoundsPen
                from fontTools.pens.transformPen import TransformPen
                from fontTools.svgLib.path import parse_path
                bounds = BoundsPen(None)
                for d, matrix, *_ in raw:
                    parse_path(d, TransformPen(bounds, matrix))
                if bounds.bounds:
                    left, top, right, bottom = bounds.bounds
                    scale = min(1, size*1.25/max(bottom-top, 1))
                    transform = (scale, 0, 0, scale, px-scale*(left+align*(right-left)),
                                 py-scale*bottom)
                    page.extend((d, _mul(transform, matrix), *(color or [ink]))
                                for d, matrix, *color in raw)
                    return
            except ValueError:
                pass
        if bank and not prose:
            try:
                def pick(key, options):
                    form = rng.choice(options)
                    if natural_ink:
                        from .ink_flow import pressure_outline

                        return ([pressure_outline(d, rng.uniform(0, math.tau), 1.2)
                                 for d in form[0]], *form[1:])
                    return form

                shapes = _ink_math(value, size, bank, rng, pick)
            except ValueError:
                shapes = None
        if shapes:
            paths, width, _, _ = shapes
            angle = rng.uniform(-.045, .045)
            transform = (math.cos(angle), math.sin(angle), -math.sin(angle), math.cos(angle),
                         px-align*width, py)
            page.extend((d, _mul(transform, matrix), ink) for d, matrix in paths)
            return
        if not prose:
            # Keep available handwritten symbols even when punctuation is missing.
            pieces = []
            for char in value:
                part = None
                if bank:
                    try:
                        part = _ink_math(char, size, bank, rng, lambda key, options: rng.choice(options))
                    except ValueError:
                        pass
                pieces.append((char, part, part[1] if part else size*.74))
            cursor = px-align*sum(width for _, _, width in pieces)
            for char, part, width in pieces:
                if part:
                    transform = _translate(cursor, py)
                    page.extend((d, _mul(transform, matrix), ink) for d, matrix in part[0])
                else:
                    _fallback_label(char, cursor, py, size, 0, stroke)
                cursor += width

    label("График системы уравнений", 58, 70, 26, prose=True)
    label(_equation(m, b), 70, 112, 19)
    label(_equation(n, c), 290, 112, 19)

    step = max(1, math.ceil(max(abs(x), max(0, b, c, y)-min(0, b, c, y))/10))
    def lower(*values):
        return math.floor((min(values)+max(values))/(2*step))-6

    left, low = lower(0, x), lower(0, b, c, y)
    def xy(a, h):
        return 58+40*(a/step-left), 652-40*(h/step-low)

    ox, oy = xy(0, 0)
    cx, cy = xy(x, y)
    horizontal = line((49, oy), (550, oy), 1.45, anchors=[(ox, oy)], roughness=2.1)
    vertical = line((ox, 663), (ox, 161), 1.45, anchors=[(ox, oy)], roughness=2.1)
    # Open, separately drawn arrowheads leave natural pen lifts.
    stroke([(541, oy-4.8), (546, oy-2.5), (551, oy)], 1.35)
    stroke([(551, oy), (546.5, oy+2), (542, oy+5.2)], 1.35)
    stroke([(ox-4.5, 170), (ox-2.2, 165), (ox, 160)], 1.35)
    stroke([(ox, 160), (ox+2.2, 165), (ox+4.8, 169)], 1.35)
    for i in range(13):
        px, py = 58+40*i, 652-40*i
        vx, vy = (i+left)*step, (i+low)*step
        if vx:
            _, axis_y = axis_position(horizontal, px, 0)
            stroke([(px+rng.uniform(-.8, .8), axis_y-rng.uniform(3.0, 4.5)),
                    (px+rng.uniform(-.4, .4), axis_y+rng.uniform(3.5, 5.2))], 1.1)
            label(str(vx), px+1, axis_y+22, 16, .5)
        if vy:
            axis_x, _ = axis_position(vertical, py, 1)
            stroke([(axis_x-rng.uniform(3.1, 4.5), py+rng.uniform(-.5, .5)),
                    (axis_x+rng.uniform(3.5, 5.1), py+rng.uniform(-.7, .7))], 1.1)
            label(str(vy), axis_x-10, py+5, 16, 1)
    label("0", ox-8, oy+20, 16, 1)
    label("x", 554, oy+4, 20)
    label("y", ox+3, 153, 20)

    # Draw projections as separate, uneven pen marks from the intersection.
    for a, z in [((cx, cy), (cx, oy)), ((cx, cy), (ox, cy))]:
        length = math.dist(a, z)
        if length < 1:
            continue
        dx, dy = (z[0]-a[0])/length, (z[1]-a[1])/length

        def at(distance, offset=0):
            return a[0]+distance*dx-dy*offset, a[1]+distance*dy+dx*offset

        distance = 0
        while distance < length:
            end = min(length, distance+rng.uniform(3.5, 6.5))
            stroke([at(distance), at((distance+end)/2, rng.uniform(-.35, .35)),
                    at(end)], rng.uniform(.72, 1.02), guide)
            distance = end+rng.uniform(2.2, 4.2)

    for slope, intercept in [(m, b), (n, c)]:
        start, end = left*step, (left+12)*step
        if slope:
            limits = sorted(((low*step-intercept)/slope, ((low+12)*step-intercept)/slope))
            start, end = max(start, limits[0]), min(end, limits[1])
        if start <= end:
            line(xy(start, slope*start+intercept), xy(end, slope*end+intercept),
                 1.8, anchors=[(cx, cy)] if start < x < end else [], roughness=2.2)
    phase = rng.uniform(-.6, .6)
    ring = []
    for i in range(15):
        angle = phase+i*math.tau/13
        radius = 3.1 + .35*math.sin(2*angle+phase) + .18*math.cos(3*angle)
        ring.append((cx+radius*math.cos(angle), cy+.90*radius*math.sin(angle)))
    stroke(ring, rng.uniform(1.15, 1.45))
    label("A", cx+10, cy-20, 15)
    label("A("+_number(x)+";"+_number(y)+")", 58, 728, 22)
    return page


def _number(value):
    return f"{value or 0:g}"


def _equation(slope, intercept):
    term = {1: "x", -1: "-x", 0: ""}.get(slope, f"{slope:g}x")
    return "y="+term+(f"{intercept:+g}" if term and intercept else
                       ("" if term else f"{intercept:g}"))


def _fallback_label(value, px, py, size, align, stroke):
    # Normalized, open pen trajectories. These remain available without a personal math bank.
    forms = {
        "0": [[(.53,.06),(.19,.18),(.12,.62),(.27,.96),(.6,.9),(.73,.46),(.65,.12),(.45,.06)]],
        "1": [[(.2,.3),(.48,.08),(.44,.94)]],
        "2": [[(.12,.26),(.38,.07),(.66,.13),(.67,.35),(.43,.58),(.12,.92),(.72,.88)]],
        "3": [[(.13,.18),(.48,.07),(.69,.17),(.57,.4),(.31,.49),(.61,.51),(.7,.69),(.52,.9),(.15,.91)]],
        "4": [[(.55,.06),(.12,.62),(.73,.57)],[(.58,.1),(.48,.95)]],
        "5": [[(.71,.1),(.27,.13),(.18,.48),(.47,.42),(.7,.56),(.65,.79),(.4,.94),(.13,.88)]],
        "6": [[(.65,.09),(.35,.25),(.16,.59),(.2,.86),(.45,.94),(.68,.76),(.61,.52),(.36,.48),(.18,.63)]],
        "7": [[(.1,.16),(.72,.1),(.51,.42),(.32,.94)]],
        "8": [[(.45,.48),(.16,.26),(.3,.08),(.56,.09),(.68,.27),(.45,.48),(.17,.71),(.23,.91),(.52,.94),(.72,.75),(.45,.48)]],
        "9": [[(.64,.42),(.43,.51),(.17,.4),(.19,.16),(.44,.07),(.68,.19),(.62,.57),(.36,.94)]],
        "p": [[(.25,.36),(.19,.65),(.11,1.08)],[(.21,.57),(.42,.34),(.65,.39),(.65,.59),(.43,.75),(.18,.72)]],
        "V": [[(.1,.13),(.23,.52),(.34,.95),(.53,.58),(.73,.09)]],
        "x": [[(.12,.35),(.32,.44),(.64,.91)],[(.66,.31),(.4,.62),(.13,.91)]],
        "y": [[(.13,.31),(.27,.76),(.49,.69),(.69,.29),(.52,.79),(.29,1.08),(.12,1.04)]],
        "A": [[(.08,.94),(.44,.08),(.67,.94)],[(.2,.65),(.58,.61)]],
        "-": [[(.1,.54),(.68,.5)]], "+": [[(.1,.53),(.7,.51)],[(.43,.2),(.4,.86)]],
        "=": [[(.11,.42),(.7,.39)],[(.12,.66),(.69,.63)]],
        "(": [[(.56,.05),(.26,.32),(.22,.72),(.43,1)]],
        ")": [[(.23,.05),(.51,.32),(.53,.72),(.31,1)]],
        ";": [[(.36,.43),(.38,.46)],[(.4,.78),(.3,1)]],
        ".": [[(.34,.88),(.38,.91)]],
        "e": [[(.13,.62),(.53,.43),(.65,.26),(.48,.2),(.23,.41),(.14,.72),(.3,.91),(.68,.77)]],
    }
    advance = size*.74
    x = px-align*advance*len(value)
    for char in value:
        for path in forms.get(char, []):
            stroke([(x+a*size, py-size+b*size) for a, b in path], max(.65, size*.065))
        x += advance
