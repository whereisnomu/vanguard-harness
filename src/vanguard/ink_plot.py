"""Vector coordinate drawing in the same point system as handwriting pages."""
import math

from .handwriting import IDENTITY, _math_path, _translate


def graph(m, b, n, c):
    if not all(math.isfinite(v) and abs(v) <= 10000 for v in (m, b, n, c)) or m == n:
        raise ValueError("Plot requires bounded coefficients and a unique intersection")
    x = (c-b)/(m-n)
    y = m*x+b
    if not math.isfinite(y) or max(abs(x), abs(y)) > 10000:
        raise ValueError("Intersection lies outside the supported plotting range")
    page = []
    navy, blue, red, grey = "#162858", "#1758ae", "#b44129", "#63768b"

    def line(x1, y1, x2, y2, color, weight=1):
        angle = math.atan2(y2-y1, x2-x1)
        dx, dy = math.sin(angle)*weight/2, -math.cos(angle)*weight/2
        page.append((f"M{x1+dx} {y1+dy} L{x2+dx} {y2+dy} L{x2-dx} {y2-dy} "
                     f"L{x1-dx} {y1-dy}Z", IDENTITY, color))

    def label(value, px, py, size=13, color=navy, align=0):
        d, start, width, _, _ = _math_path(value, size)
        page.append((d, _translate(px-start-align*width, py), color))

    def title(value, px, py, size):
        from matplotlib.textpath import TextPath
        from matplotlib.path import Path
        shape = TextPath((0, 0), value, size=size)
        ops = {Path.MOVETO: "M", Path.LINETO: "L", Path.CURVE3: "Q", Path.CURVE4: "C"}
        commands = []
        for points, op in shape.iter_segments(curves=True, simplify=False):
            if op == Path.CLOSEPOLY:
                commands.append("Z")
            elif op in ops:
                commands.append(ops[op]+" ".join(f"{p:.3f}" for p in points))
        page.append((" ".join(commands), (1, 0, 0, -1, px, py), navy))

    title("График системы уравнений", 58, 65, 26)
    for i, (slope, intercept, color) in enumerate(((m, b, blue), (n, c, red))):
        pos = 59 + 242*i
        line(pos, 109, pos+28, 109, color, 2.6)
        term = {1: "x", -1: "-x", 0: ""}.get(slope, f"{slope:g}x")
        value = f"{intercept:+g}" if term and intercept else ("" if term else f"{intercept:g}")
        label("y="+term+value, pos+39, 114, 18, color)
    step = max(1, math.ceil(max(abs(x), max(0, b, c, y)-min(0, b, c, y))/10))
    # Equal scales, with room for both intercepts, the origin and the intersection.
    def lower(*values):
        return math.floor((min(values)+max(values))/(2*step))-6

    left, low = lower(0, x), lower(0, b, c, y)
    def xy(a, h):
        return 58+40*(a/step-left), 652-40*(h/step-low)

    ox, oy = xy(0, 0)
    for i in range(13):
        px, py = 58+40*i, 652-40*i
        line(px, 172, px, 652, "#dce4ef", .65)
        line(58, py, 538, py, "#dce4ef", .65)
        if i+left:
            label(str((i+left)*step), px, oy+17, 11, grey, .5)
        if i+low:
            label(str((i+low)*step), ox-14, py+3, 11, grey, 1)
    line(48, oy, 548, oy, navy, 1.25)
    line(ox, 662, ox, 162, navy, 1.25)
    page.extend([(f"M550 {oy}l-9 -4v8Z", IDENTITY, navy),
                 (f"M{ox} 159l-4 9h8Z", IDENTITY, navy)])
    label("0", ox-7, oy+15, 11, grey, 1)
    label("x", 556, oy+4, 16)
    label("y", ox-5, 147, 16)
    cx, cy = xy(x, y)
    for endx, endy in [(cx, oy), (ox, cy)]:
        count = max(1, round(math.hypot(endx-cx, endy-cy)/8))
        for i in range(count):
            line(cx+(endx-cx)*i/count, cy+(endy-cy)*i/count,
                 cx+(endx-cx)*(i+.55)/count, cy+(endy-cy)*(i+.55)/count, grey)
    for slope, intercept, color in [(m, b, blue), (n, c, red)]:
        start, end = left*step, (left+12)*step
        if slope:
            limits = sorted(((low*step-intercept)/slope, ((low+12)*step-intercept)/slope))
            start, end = max(start, limits[0]), min(end, limits[1])
        line(*xy(start, slope*start+intercept), *xy(end, slope*end+intercept), color, 2.3)
    for radius, color in [(6, "#ffffff"), (4, navy)]:
        page.append((f"M{-radius} 0 A{radius} {radius} 0 1 1 {radius} 0 "
                     f"A{radius} {radius} 0 1 1 {-radius} 0Z", _translate(cx, cy), color))
    label("A", cx, cy-22, 16, align=.5)
    line(58, 702, 538, 702, "#ccd7e4")
    title("Точка пересечения", 58, 748, 18)
    label(f"A({x or 0:g};\\ {y or 0:g})", 538, 748, 21, align=1)
    return page
