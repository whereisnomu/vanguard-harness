"""Handwritten p-V diagrams for ideal-gas Carnot cycles."""

from dataclasses import dataclass
import math
import random


@dataclass(frozen=True)
class CarnotCycle:
    """A cycle in units of its initial volume and pressure."""
    hot: float
    cold: float
    gamma: float
    expansion: float = 1.7

    def __post_init__(self):
        if not all(math.isfinite(x) for x in (self.hot, self.cold, self.gamma, self.expansion)):
            raise ValueError("Carnot parameters must be finite")
        if not (self.hot > self.cold > 0 and self.gamma > 1 and self.expansion > 1):
            raise ValueError("Require hot > cold > 0, gamma > 1 and expansion > 1")
        log_ratio = (math.log(self.hot)-math.log(self.cold))/(self.gamma-1)
        if log_ratio > math.log(1_000_000) or self.expansion > 1000:
            raise ValueError("Carnot volume ratio exceeds the supported plotting range")

    @property
    def temperature_ratio(self):
        return self.cold/self.hot

    @property
    def adiabatic_ratio(self):
        return math.exp((math.log(self.hot)-math.log(self.cold))/(self.gamma-1))

    @property
    def states(self):
        q, e, r = self.adiabatic_ratio, self.expansion, self.temperature_ratio
        return ((1, 1), (e, 1/e), (e*q, r/(e*q)), (q, r/q))

    def pressure(self, leg, volume):
        """Pressure on the numbered leg, starting with hot isothermal expansion."""
        if leg not in range(4) or not math.isfinite(volume) or volume <= 0:
            raise ValueError("Expected a leg from 0 to 3 and a positive finite volume")
        v, p = self.states[leg]
        exponent = 1 if leg in (0, 2) else self.gamma
        return p*(v/volume)**exponent


def _distance(a, b):
    return math.hypot(a[0]-b[0], a[1]-b[1])


def _segment_distance(point, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    squared = dx*dx + dy*dy
    t = max(0, min(1, ((point[0]-a[0])*dx + (point[1]-a[1])*dy)/squared)) if squared else 0
    return _distance(point, (a[0]+t*dx, a[1]+t*dy))


def _bounded_curve(original, drawn, neighbors):
    """Keep pen deviations small where two mathematical curves approach each other."""
    segments = [(a, b) for curve in neighbors for a, b in zip(curve, curve[1:])]
    if not segments:
        return drawn
    result = []
    for p, q in zip(original, drawn):
        gap = min(_segment_distance(p, a, b) for a, b in segments)
        displacement = _distance(p, q)
        factor = min(1, .22*gap/displacement) if displacement else 1
        result.append((p[0]+factor*(q[0]-p[0]), p[1]+factor*(q[1]-p[1])))
    return result


def _pen_curve(points, trace, rng, roughness=1.3):
    """Add a small continuous pen deviation while keeping the end states fixed."""
    from .ink_strokes import _sample

    bow, ripple = rng.uniform(-.68, .68)*roughness, rng.uniform(-.27, .27)*roughness
    correction = rng.uniform(-.22, .22)*roughness
    result = [points[0]]
    for i in range(1, len(points)-1):
        a, b = points[i-1], points[i+1]
        dx, dy = b[0]-a[0], b[1]-a[1]
        length = math.hypot(dx, dy) or 1
        t = i/(len(points)-1)
        measured = _sample(trace, t)*roughness*.5 if trace else 0
        offset = math.sin(math.pi*t) * max(
            -roughness, min(roughness, measured+bow+ripple*math.cos(math.tau*t)
                            + correction*math.sin(3*math.pi*t)))
        x, y = points[i]
        result.append((x-dy/length*offset, y+dx/length*offset))
    return [*result, points[-1]]


def graph(hot, cold, gamma, *, bank=None, style=None, seed=0, expansion=3.0, natural_ink=False):
    """Draw a cycle with linear, normalized p and V axes and directional arrows."""
    from .handwriting import IDENTITY, _ink_math, _mul, _translate, layout
    from .ink_plot import _fallback_label
    from .ink_strokes import bowed_line, handwritten_ink, pen_stroke, surface_ink

    cycle = CarnotCycle(hot, cold, gamma, expansion)
    rng = random.Random(seed)
    page = []

    def stroke(points, width=1.4):
        profiles = style.get("pen_lines", []) if style else []
        length = sum(math.dist(a, b) for a, b in zip(points, points[1:]))
        detail = rng.choice(profiles).get("detail") if profiles and length > 80 else None
        if natural_ink and length > 6:
            page.extend((path, IDENTITY, color) for path, color in
                        handwritten_ink(points, width*1.12, rng, detail, expressive=True))
            return
        if length > 80:
            page.extend((path, IDENTITY, color) for path, color in
                        surface_ink(points, width, rng, detail))
        else:
            page.append((pen_stroke(points, width, rng), IDENTITY))

    def label(value, x, y, size=15):
        # The available 1 and 4 specimens can resemble each other at diagram size.
        # Use the open pen forms for these two state labels.
        if bank and value not in ("1", "4"):
            aliases = dict(bank)
            if "p" not in aliases and "р" in aliases:
                aliases["p"] = aliases["р"]
            try:
                from .ink_math_forms import select_math_form
                from .ink_flow import pressure_outline

                def pick(key, options):
                    form = select_math_form(options, rng)
                    if natural_ink:
                        return ([pressure_outline(d, rng.uniform(0, math.tau), 1.2)
                                 for d in form[0]], *form[1:])
                    return form

                shape = _ink_math(value, size, aliases, rng, pick)
            except ValueError:
                shape = None
            if shape:
                angle = rng.uniform(-.045, .045)
                transform = _mul(_translate(x, y), (math.cos(angle), math.sin(angle),
                                 -math.sin(angle), math.cos(angle), 0, 0))
                color = rng.choice(("#19294f", "#1e3059", "#273963")) if natural_ink else "#162858"
                page.extend((d, _mul(transform, matrix), color) for d, matrix in shape[0])
                return
        if value in ("1", "2", "3", "4", "p", "V"):
            # Keep short diagram labels distinguishable even with sparse digit samples.
            def varied_stroke(points, width):
                shear = rng.uniform(-.035, .035)
                stretch = rng.uniform(.98, 1.02)
                stroke([(px + shear*(py-y), y + stretch*(py-y)) for px, py in points], width)
            _fallback_label(value, x, y, size, 0, varied_stroke)
            return
        _fallback_label(value, x, y, size, 0, stroke)

    def prose(title, blocks, size, shift=0):
        if bank:
            try:
                lines = layout({"title": title, "blocks": blocks}, bank, seed=seed, size=size,
                               style=style, natural_ink=natural_ink)
                if len(lines) == 1:
                    page.extend((d, _mul(_translate(0, shift), matrix), *color)
                                for d, matrix, *color in lines[0])
                    return
            except ValueError:
                pass
        # A partial handwriting bank must still produce a readable legend.
        try:
            from matplotlib.font_manager import FontProperties
            from matplotlib.path import Path
            from matplotlib.textpath import TextPath
        except ImportError as exc:
            raise ValueError("Install the handwriting extra to render diagram labels") from exc
        for index, value in enumerate([title, *(block["text"] for block in blocks)]):
            outline = TextPath((0, 0), value, size=size, prop=FontProperties(family="DejaVu Sans"))
            commands = []
            for coords, code in outline.iter_segments(curves=True, simplify=False):
                op = {Path.MOVETO: "M", Path.LINETO: "L", Path.CURVE3: "Q",
                      Path.CURVE4: "C", Path.CLOSEPOLY: "Z"}.get(code)
                if op:
                    commands.append(op + (" ".join(f"{n:.3f}" for n in coords) if op != "Z" else ""))
            page.append((" ".join(commands), (1, 0, 0, -1, 31, 44+shift+index*size*1.65)))

    prose("Схема цикла Карно", [], 28)
    states = cycle.states
    xmax = states[2][0]*1.045
    def xy(v, p):
        return 65+478*v/xmax, 520-365*p/1.1

    # Keep the axis endpoints fixed while allowing a slow hand-drawn bend.
    def axis(a, b):
        profiles = style.get("pen_lines", []) if style else []
        trace = rng.choice(profiles).get("offsets") if profiles else None
        pts = bowed_line(a, b, rng, roughness=4.5, profile=trace)
        stroke(pts)
    axis((65, 520), (543, 520))
    axis((65, 520), (65, 150))
    stroke([(536, 516), (543, 520), (536, 524)])
    stroke([(61, 158), (65, 150), (69, 158)])
    label("p", 49, 143, 24)
    label("V", 548, 529, 24)

    exact_curves = []
    for leg in range(4):
        first, _ = states[leg]
        last, _ = states[(leg+1) % 4]
        points = []
        # Logarithmic sampling distributes points along steep portions of the curve.
        for i in range(81):
            v = first*math.exp(math.log(last/first)*i/80)
            points.append(xy(v, cycle.pressure(leg, v)))
        exact_curves.append(points)

    curves = []
    for leg, points in enumerate(exact_curves):
        # Preserve the states and avoid crossing adjacent legs as the pen varies.
        profiles = style.get("pen_lines", []) if style else []
        trace = rng.choice(profiles).get("offsets") if profiles else None
        drawn = _pen_curve(points, trace, rng, roughness=4.2)
        points = _bounded_curve(points, drawn, [c for j, c in enumerate(exact_curves) if j != leg])
        curves.append(points)
        stroke(points, rng.uniform(1.35, 1.7) if natural_ink else 1.6)

    for index, points in enumerate(curves):
        others = [p for j, curve in enumerate(curves) if j != index for p in curve]
        candidates = range(20, 61)
        k = max(candidates, key=lambda i: min(12, min(_distance(points[i], p) for p in others))
                - .08*abs(i-40))
        x, y = points[k]
        dx, dy = points[k+1][0]-points[k-1][0], points[k+1][1]-points[k-1][1]
        norm = math.hypot(dx, dy) or 1
        dx, dy = dx/norm, dy/norm
        stroke([(x-7*dx+3*dy, y-7*dy-3*dx), (x, y),
                (x-7*dx-3*dy, y-7*dy+3*dx)], 1.3)

    occupied = []
    preferred = [(-13, -8), (7, -8), (8, -8), (-24, 18)]
    for i, (v, p) in enumerate(states, 1):
        x, y = xy(v, p)
        stroke([(x-1, y), (x, y-1), (x+1, y), (x, y+1), (x-1, y)], 1.9)
        offsets = [preferred[i-1], (-13, -8), (7, -8), (-4, 31), (9, 27), (-19, 13)]
        all_points = [point for curve in curves for point in curve]
        def score(offset):
            dx, dy = offset
            center = (x+dx+5, y+dy-6)
            clearance = min(_distance(center, point) for point in all_points)
            collision = sum(_distance(center, point) < 14 for point in occupied)
            return (min(clearance, 10) - 20*collision
                    - 1.2*_distance(offset, preferred[i-1]))
        dx, dy = max(offsets, key=score)
        label(str(i), x+dx, y+dy, 23)
        occupied.append((x+dx+5, y+dy-6))

    prose("1-2. Изотерма нагревателя.", [
        {"text": "2-3. Адиабата."},
        {"text": "3-4. Изотерма холодильника."},
        {"text": "4-1. Адиабата."},
    ], 26, 555)
    return page
