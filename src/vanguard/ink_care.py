"""Bounded typographic controls for the handwriting care scale."""

from dataclasses import dataclass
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
        return 1 + .08 * (.5 - self.care)

    @property
    def height(self):
        return 1 + .06 * (self.care - .5)

    @property
    def lean(self):
        return .08 * (.5 - self.care)

    @property
    def outline(self):
        return .35 + (1 - self.care)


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
