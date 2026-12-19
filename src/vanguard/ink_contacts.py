"""Choose nearby outline contacts when a single extreme gives a poor join."""
from functools import lru_cache
import math


@lru_cache(maxsize=4096)
def _samples(path):
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.svgLib.path import parse_path

    pen = RecordingPen()
    parse_path(path, pen)
    current = origin = None
    samples = []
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
        degree = len(controls)-1
        steps = 8 if degree == 1 else 12
        for i in range(steps+1):
            t = i/steps
            x, y = (sum(math.comb(degree, j)*(1-t)**(degree-j)*t**j*p[k]
                        for j, p in enumerate(controls)) for k in (0, 1))
            dx, dy = (degree*sum(math.comb(degree-1, j)*(1-t)**(degree-1-j)*t**j
                                 *(controls[j+1][k]-controls[j][k])
                                 for j in range(degree)) for k in (0, 1))
            if 49 <= y <= 76 and abs(dx) > 1e-5:
                samples.append((x, y, dx, dy))
        current = controls[-1]
    return tuple(samples)


def _near(shape, side):
    paths, matrix = shape
    groups = [_samples(path) for path in paths]
    groups = [g for g in groups if g]
    if not groups:
        return []
    spans = [max(p[0] for p in g)-min(p[0] for p in g) for g in groups]
    largest = max(spans)
    points = [p for group, span in zip(groups, spans, strict=True)
              if span >= max(2, largest*.35) for p in group]
    if not points:
        return []
    edge = (min if side == 0 else max)(p[0] for p in points)
    a, b, c, d, e, f = matrix
    result = []
    for x, y, dx, dy in points:
        distance = abs(x-edge)
        if distance > min(9, max(3, largest*.27)):
            continue
        vx, vy = a*dx+c*dy, b*dx+d*dy
        if abs(vx) < 1e-5:
            continue
        slope = max(-.9, min(.9, vy/vx))
        result.append((a*x+c*y+e, b*x+d*y+f, slope, distance))
    return result


def short_contacts(left, right, size):
    """Return a short compatible pair of points on the outlines, or None."""
    if size <= 0:
        return None
    tails, heads = _near(left, 1), _near(right, 0)
    best = None
    for a in tails:
        for b in heads:
            dx, dy = b[0]-a[0], b[1]-a[1]
            if not 0 < dx < size*.22 or abs(dy) >= size*.08 or abs(a[2]-b[2]) > 1.2:
                continue
            cost = (abs(dy)/size*3 + dx/size*.5 + (a[3]+b[3])*.003
                    + abs(a[2]-b[2])*.015)
            if best is None or cost < best[0]:
                best = (cost, a[:3], b[:3])
    return (best[1], best[2]) if best else None
