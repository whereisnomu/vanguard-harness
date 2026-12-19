"""A bounded simulation of changing writing pace across lines."""
import math
import json
import random
from pathlib import Path


class MoodMap:
    """A fictional writing-effort and energy timeline, in document progress units."""

    def __init__(self, points):
        if not isinstance(points, list) or not 2 <= len(points) <= 64:
            raise ValueError("Mood map requires 2..64 points")
        checked = []
        for point in points:
            try:
                values = tuple(float(point[key]) for key in ("at", "care", "energy"))
            except (KeyError, TypeError, ValueError, OverflowError) as exc:
                raise ValueError("Mood points require numeric at, care and energy") from exc
            if not all(math.isfinite(v) and 0 <= v <= 1 for v in values):
                raise ValueError("Mood point values must be finite and between 0 and 1")
            if checked and values[0] <= checked[-1][0]:
                raise ValueError("Mood points must have increasing at values")
            checked.append(values)
        if checked[0][0] != 0 or checked[-1][0] != 1:
            raise ValueError("Mood map must start at 0 and end at 1")
        self.points = checked

    @classmethod
    def generated(cls, seed):
        rng = random.Random(seed ^ 0x7B31)
        profiles = (
            [(0, .74), (.19, .90), (.43, .30), (.59, .25), (.78, .73), (1, .48)],
            [(0, .72), (.17, .45), (.34, .82), (.61, .24), (.82, .58), (1, .69)],
            [(0, .78), (.25, .87), (.46, .42), (.65, .66), (.85, .23), (1, .35)],
            [(0, .58), (.18, .83), (.37, .68), (.55, .22), (.72, .39), (.88, .70), (1, .5)],
        )
        points, energy = [], rng.uniform(.65, .85)
        for at, care in rng.choice(profiles):
            if 0 < at < 1:
                at += rng.uniform(-.035, .035)
            if at > 0:
                energy = .55*energy + .45*rng.uniform(.20, .95)
            points.append(dict(at=at, care=max(0, min(1, care+rng.uniform(-.08, .08))),
                               energy=energy))
        return cls(points)

    @classmethod
    def constant_care(cls, level):
        """Create a fixed care schedule from the public 0..100 scale."""
        from .ink_care import CareStyle

        care = CareStyle.from_percent(level).care
        return cls([dict(at=at, care=care, energy=.65) for at in (0, 1)])

    @classmethod
    def read(cls, path):
        source = Path(path)
        if source.stat().st_size > 65536:
            raise ValueError("Mood map exceeds 64 KiB")
        data = json.loads(source.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError("Mood map must be a JSON object with points")
        return cls(data.get("points"))

    def at(self, progress):
        progress = max(0, min(1, progress))
        for left, right in zip(self.points, self.points[1:]):
            if progress <= right[0]:
                t = (progress-left[0])/(right[0]-left[0])
                t = t*t*(3-2*t)
                return tuple(a+(b-a)*t for a, b in zip(left[1:], right[1:]))
        return self.points[-1][1:]

    def as_dict(self):
        return {"points": [dict(at=at, care=care, energy=energy) for at, care, energy in self.points]}

    def svg(self):
        """Return a visual preview of the same interpolated timeline used for writing."""
        def x(t):
            return 65+735*t

        def y(v):
            return 290-220*v

        parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 355">',
                 '<rect width="840" height="355" fill="#fff"/>',
                 '<g font-family="Arial, sans-serif" font-size="14" fill="#26334a">',
                 '<text x="65" y="30" font-size="21">Карта манеры письма</text>']
        for value in (0, .25, .5, .75, 1):
            parts.append(f'<path d="M65 {y(value):.1f} H800" stroke="#dce1ea"/>')
            parts.append(f'<text x="55" y="{y(value)+5:.1f}" text-anchor="end">{value:g}</text>')
        for index, color in ((0, "#285bb5"), (1, "#b85c22")):
            coords = " ".join(f"{x(i/160):.2f},{y(self.at(i/160)[index]):.2f}" for i in range(161))
            parts.append(f'<polyline points="{coords}" fill="none" stroke="{color}" stroke-width="2.5"/>')
            for point in self.points:
                parts.append(f'<circle cx="{x(point[0]):.2f}" cy="{y(point[index+1]):.2f}" '
                             f'r="3" fill="{color}"/>')
        parts.extend(['<text x="65" y="313">Начало</text>',
                      '<text x="800" y="313" text-anchor="end">Конец</text>',
                      '<path d="M290 337 h24" stroke="#285bb5" stroke-width="3"/>',
                      '<text x="320" y="342">Аккуратность</text>',
                      '<path d="M465 337 h24" stroke="#b85c22" stroke-width="3"/>',
                      '<text x="495" y="342">Энергия</text>', '</g></svg>'])
        return "\n".join(parts)


class PaceState:
    """Correlate small shape changes across a line without assuming fatigue increases."""
    def __init__(self, amount, rng):
        if not math.isfinite(amount) or not 0 <= amount <= 1:
            raise ValueError("Writing variation must be between 0 and 1")
        self.amount = amount
        self.rng = rng
        self.value = 0.0

    def next_line(self):
        if self.amount:
            self.value = max(-1, min(1, .82*self.value + .32*self.rng.uniform(-1, 1)))

    def at(self, x, phase):
        return self.amount*(.82*self.value + .18*math.sin(phase + x/95))
