"""Slowly varying pen motion and ink tone for optional handwritten rendering."""

import math
import random
from functools import lru_cache


class InkFlow:
    """Correlate motion across words and lines without assuming increasing fatigue."""
    def __init__(self, seed):
        self.rng = random.Random(seed ^ 0x6A19)
        self.state = [0.0]*4
        self.line = 0.0
        self.phase = self.rng.uniform(0, math.tau)
        self.knots = [self.rng.uniform(-1, 1) for _ in range(7)]
        self.slope = self.rng.uniform(-.035, .035)
        self.care = self.energy = .5

    def set_mood(self, care, energy):
        """Set simulated attention to neatness and available energy."""
        self.care, self.energy = care, energy

    def next_line(self):
        self.line = max(-1, min(1, .72*self.line + .38*self.rng.uniform(-1, 1)))
        self.phase += self.rng.uniform(.4, 1.1)
        self.knots = [.4 * value + .6 * self.rng.uniform(-1, 1) for value in self.knots]
        self.slope = .7 * self.slope + .3 * self.rng.uniform(-.045, .045)

    def baseline(self, x, size):
        """A continuous, gently wandering baseline in page coordinates."""
        t = max(0, min(1, (x - 31) / 520)) * (len(self.knots) - 1)
        i = min(int(t), len(self.knots) - 2)
        f = t - i
        f = f * f * (3 - 2 * f)
        return size * .18 * (.75+.5*(1-self.care)) * (self.knots[i] * (1 - f) + self.knots[i + 1] * f)

    def pressure(self, index=0):
        """Quantized, correlated variation for individual ink outlines."""
        phase = round(((self.phase + index * .73) % math.tau) * 2) / 2
        amount = 1.1 if self.state[1] < -.25 else 1.65 if self.state[1] > .25 else 1.35
        return phase, round(amount * (.91+.12*(1-self.care)+.06*self.energy), 1)

    def tilt(self, x):
        """Slowly changing line angle, anchored at the left margin."""
        return (x - 31) * self.slope

    def word(self):
        for i in range(len(self.state)):
            self.state[i] = max(-1, min(1, .70*self.state[i] + .42*self.rng.uniform(-1, 1)))
        a, b, c, d = self.state
        self.phase += self.rng.uniform(.22, .65)
        looseness = .75+.5*(1-self.care)
        return (round(1+.09*a*looseness, 4), round(1+.085*b*looseness, 4),
                round((.075*c+.018*self.line)*looseness, 4),
                round((2.1*d+.20*self.line)*looseness, 4))

    def tone(self, index=0):
        value = (self.state[1]*.6 + self.state[3]*.4 + .20 * math.sin(self.phase + index * .8)
                 + .12*(.5-self.care) + .10*(.5-self.energy))
        palette = ("#142349", "#19294f", "#1e3059", "#273963", "#33456e", "#415276")
        return palette[max(0, min(5, round(2.2+5*value)))]


@lru_cache(maxsize=16384)
def vary_outline(path, advance, baseline, phase, amount):
    """Apply a smooth, sub-stroke displacement while keeping the outline closed."""
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.svgLib.path import parse_path

    recorded = RecordingPen()
    parse_path(path, recorded)
    output = SVGPathPen(None)
    for operation, points in recorded.value:
        changed = []
        for point in points:
            if point is None:
                changed.append(None)
                continue
            x, y = point
            t = max(0, min(1, x/max(advance, 1)))
            dx = amount*.55*math.sin(math.pi*t)*math.sin(y/17+phase)
            dy = amount*(.65*math.sin(x/12+phase)
                         + .045*(y-baseline)*math.sin(x/20+phase))
            changed.append((x+dx, y+dy))
        getattr(output, operation)(*changed)
    return output.getCommands()


@lru_cache(maxsize=16384)
def pressure_outline(path, phase, amount):
    """Vary the width of closed ink contours, keeping small details bounded."""
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.svgLib.path import parse_path

    recorded = RecordingPen()
    parse_path(path, recorded)
    groups = []
    current = []
    for operation, args in recorded.value:
        if operation == "moveTo" and current:
            groups.append(current)
            current = []
        current.append((operation, args))
        if operation in ("closePath", "endPath"):
            groups.append(current)
            current = []
    if current:
        groups.append(current)

    def vertices(group):
        points = []
        for _, args in group:
            for point in args:
                if point is not None and (not points or point != points[-1]):
                    points.append(point)
        if len(points) > 1 and points[-1] == points[0]:
            points.pop()
        return points

    def area(points):
        return sum(x * v - u * y for (x, y), (u, v) in
                   zip(points, points[1:] + points[:1], strict=True)) / 2

    outlines = [vertices(group) for group in groups]
    areas = [area(points) if len(points) >= 3 and group[-1][0] == "closePath" else 0
             for group, points in zip(groups, outlines, strict=True)]
    outer_area = max(areas, key=abs, default=0)
    if abs(outer_area) < 1:
        return path
    direction = 1 if outer_area > 0 else -1
    output = SVGPathPen(None)
    for group, points, signed_area in zip(groups, outlines, areas, strict=True):
        changes = {}
        if len(points) >= 3 and abs(signed_area) >= 1:
            xs, ys = zip(*points, strict=True)
            limit = min(1, (max(xs) - min(xs)) / 8, (max(ys) - min(ys)) / 8)
            for i, (x, y) in enumerate(points):
                px, py = points[i - 1]
                nx, ny = points[(i + 1) % len(points)]
                ax, ay = x - px, y - py
                bx, by = nx - x, ny - y
                a, b = math.hypot(ax, ay), math.hypot(bx, by)
                if not a or not b:
                    continue
                tx, ty = ax / a + bx / b, ay / a + by / b
                length = math.hypot(tx, ty)
                if length < 1e-8:
                    continue
                width = max(-1.9, min(1.9, amount * (
                    .25 + .65 * math.sin(x / 9 + phase) + .25 * math.sin(y / 13 - phase)
                ))) * limit
                changes[(x, y)] = (x + direction * ty / length * width,
                                   y - direction * tx / length * width)
        for operation, args in group:
            getattr(output, operation)(*(changes.get(p, p) for p in args))
    return output.getCommands()
