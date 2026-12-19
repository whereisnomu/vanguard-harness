"""Bounded typographic controls for the handwriting care scale."""

from dataclasses import dataclass
from functools import lru_cache
import math
from statistics import median


@dataclass(frozen=True)
class CareStyle:
    """A shared word-level shape profile. Care runs from 0 to 1."""

    care: float

    def __post_init__(self):
        if (isinstance(self.care, bool) or not isinstance(self.care, (int, float))
                or not math.isfinite(self.care) or not 0 <= self.care <= 1):
            raise ValueError("care must be a finite number between 0 and 1")

    @classmethod
    def from_percent(cls, level):
        if (isinstance(level, bool) or not isinstance(level, (int, float))
                or not math.isfinite(level) or not 0 <= level <= 100):
            raise ValueError("care level must be a finite number between 0 and 100")
        return cls(level / 100)

    @property
    def width(self):
        return 1.14 - .22 * self.care

    @property
    def height(self):
        return .92 + .14 * self.care

    @property
    def lean(self):
        return .14 - .18 * self.care

    @property
    def outline(self):
        return .15 + 2.25 * (1 - self.care)


@lru_cache(maxsize=16384)
def care_outline(path, advance, baseline, care, phase):
    """Vary the curvature of an outline while keeping its baseline contacts fixed."""
    if care >= 1:
        return path
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.svgLib.path import parse_path

    pen = RecordingPen()
    parse_path(path, pen)
    output = SVGPathPen(None)
    looseness = (1-care) ** 1.2
    for operation, points in pen.value:
        changed = []
        for point in points:
            if point is None:
                changed.append(None)
                continue
            x, y = point
            v = max(-1, min(1.25, (baseline-y)/75))
            u = max(-1, min(1, x/max(advance, 1)-.5))
            dx = looseness * advance * (.14*math.sin(math.pi*v)*math.sin(phase)
                                         + .08*v*v*math.cos(phase))
            dy = looseness * 75 * .09*u*v*math.cos(phase)
            changed.append((x+dx, y+dy))
        getattr(output, operation)(*changed)
    return output.getCommands()


def form_dispersion(forms):
    """Measure how far each outline's proportions are from the local sample median."""
    from .ink_proportions import _bounds

    features = []
    for paths, advance, baseline in forms:
        boxes = [box for path in paths if (box := _bounds(path))]
        if not boxes:
            features.append(None)
            continue
        left, top = min(b[0] for b in boxes), min(b[1] for b in boxes)
        right, bottom = max(b[2] for b in boxes), max(b[3] for b in boxes)
        features.append(((right-left)/max(advance, 1), (bottom-top)/100, (baseline-bottom)/100))
    valid = [item for item in features if item is not None]
    if not valid:
        return [0] * len(forms)
    center = tuple(median(item[i] for item in valid) for i in range(3))
    return [min(1, math.sqrt(sum((a-b)**2 for a, b in zip(item, center, strict=True)))/.20)
            if item is not None else 0 for item in features]
