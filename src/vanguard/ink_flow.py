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

    def next_line(self):
        self.line = max(-1, min(1, .72*self.line + .38*self.rng.uniform(-1, 1)))
        self.phase += self.rng.uniform(.4, 1.1)

    def word(self):
        for i in range(len(self.state)):
            self.state[i] = max(-1, min(1, .70*self.state[i] + .42*self.rng.uniform(-1, 1)))
        a, b, c, d = self.state
        self.phase += self.rng.uniform(.22, .65)
        return (round(1+.065*a, 4), round(1+.06*b, 4),
                round(.055*c+.018*self.line, 4), round(1.35*d+.20*self.line, 4))

    def tone(self):
        value = self.state[1]*.6 + self.state[3]*.4
        palette = ("#17264c", "#1a2951", "#1e2d56", "#23315a", "#29375e")
        return palette[max(0, min(4, round(2+2*value)))]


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
