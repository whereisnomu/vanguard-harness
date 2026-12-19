"""Repeatable, smoothly varying slant offsets for text sections."""

import json
import math
import random
from pathlib import Path


class DirectionMap:
    """Angles are offsets in degrees from the existing style; positive leans right."""

    def __init__(self, points):
        if not isinstance(points, list) or not 2 <= len(points) <= 64:
            raise ValueError("Direction map requires 2..64 points")
        checked = []
        for point in points:
            if not isinstance(point, dict):
                raise ValueError("Direction points require numeric at and degrees")
            at, degrees = point.get("at"), point.get("degrees")
            if (any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                    for v in (at, degrees)) or not 0 <= at <= 1 or not -18 <= degrees <= 18):
                raise ValueError("Direction points require at in 0..1 and degrees in -18..18")
            if checked and at <= checked[-1][0]:
                raise ValueError("Direction points must have increasing at values")
            checked.append((at, degrees))
        if checked[0][0] != 0 or checked[-1][0] != 1:
            raise ValueError("Direction map must start at 0 and end at 1")
        self.points = checked

    @classmethod
    def generated(cls, base=0, spread=5, segments=6, seed=0):
        if (isinstance(base, bool) or isinstance(spread, bool)
                or not isinstance(base, (int, float)) or not isinstance(spread, (int, float))
                or not math.isfinite(base) or not math.isfinite(spread)
                or not -18 <= base <= 18 or not 0 <= spread <= 18-abs(base)):
            raise ValueError("Direction base and spread must stay within -18..18 degrees")
        if isinstance(segments, bool) or not isinstance(segments, int) or not 2 <= segments <= 32:
            raise ValueError("Direction segments must be an integer in 2..32")
        rng = random.Random(seed)
        previous = base
        points = []
        for i in range(segments):
            previous = .35*previous + .65*rng.uniform(base-spread, base+spread)
            points.append({"at": i/(segments-1), "degrees": round(previous, 3)})
        return cls(points)

    @classmethod
    def read(cls, path):
        path = Path(path)
        if path.stat().st_size > 65536:
            raise ValueError("Direction map exceeds 64 KiB")
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError("Direction map must be a JSON object with points")
        return cls(data.get("points"))

    def at(self, progress):
        progress = max(0, min(1, progress))
        for (start, a), (end, b) in zip(self.points, self.points[1:]):
            if progress <= end:
                t = (progress-start)/(end-start)
                t = t*t*(3-2*t)
                return a + (b-a)*t
        return self.points[-1][1]

    def as_dict(self):
        return {"points": [{"at": at, "degrees": degrees} for at, degrees in self.points]}

    def write(self, path):
        with Path(path).open("x", encoding="utf-8") as stream:
            json.dump(self.as_dict(), stream, ensure_ascii=False, indent=2)
            stream.write("\n")
